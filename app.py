import json
import os
import time
import streamlit as st
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError
from supabase import create_client

from features import (
    render_confirm_card,
    render_daily_summary,
    render_restock_export,
    render_udhaar_section,
)

load_dotenv()


def get_secret(name: str):
    val = os.getenv(name)
    if val:
        return val
    try:
        return st.secrets[name]
    except Exception:
        return None


SUPABASE_URL = get_secret("SUPABASE_URL")
SUPABASE_KEY = get_secret("SUPABASE_KEY")
GEMINI_API_KEY = get_secret("GEMINI_API_KEY")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
client = genai.Client(api_key=GEMINI_API_KEY)

st.set_page_config(page_title="ShopSaathi AI", layout="wide")
st.title("🛒 ShopSaathi — AI Kirana Assistant")


def save_to_supabase(entry: dict):
    """Saves a confirmed entry from render_confirm_card to your existing tables."""
    item_name = entry["item_name"]
    qty = float(entry["qty"])
    payment_type = entry["payment_mode"]
    customer_name = entry["customer_name"] or "Walk-in"
    total_cost = float(entry["amount"])

    # 1. Update stock in `products`
    prod_res = supabase.table("products").select("*").ilike("name", item_name).execute()
    if prod_res.data:
        product = prod_res.data[0]
        new_qty = product["stock_qty"] - qty
        supabase.table("products").update({"stock_qty": new_qty}).eq("id", product["id"]).execute()
        item_name = product["name"]
    else:
        st.warning(f"Product '{item_name}' not found in `products` table—logging transaction only.")

    # 2. Log transaction in `transactions`
    supabase.table("transactions").insert(
        {
            "request_id": entry.get("request_id"),
            "item_name": item_name,
            "qty": qty,
            "total_amount": total_cost,
            "payment_type": payment_type,
            "customer_name": customer_name,
            "model_used": entry.get("model_used"),
            "is_undone": False,
        }
    ).execute()

    # 3. Update customer udhaar balance in `customers` & log in `udhaar_entries`
    if payment_type == "udhaar" and customer_name != "Walk-in":
        cust_res = supabase.table("customers").select("*").ilike("name", customer_name).execute()
        if cust_res.data:
            cust = cust_res.data[0]
            new_bal = cust["udhaar_balance"] + total_cost
            supabase.table("customers").update({"udhaar_balance": new_bal}).eq("id", cust["id"]).execute()

        supabase.table("udhaar_entries").insert(
            {
                "request_id": entry.get("request_id"),
                "customer_name": customer_name,
                "amount": total_cost,
                "entry_type": "credit",
                "payment_mode": "udhaar",
                "note": f"{qty:g} x {item_name}",
                "is_undone": False,
            }
        ).execute()

    st.success(f"Saved! {qty:g} x {item_name} (₹{total_cost:.0f}, {payment_type}) for {customer_name}.")


def undo_last_sale(supabase_client) -> bool:
    """Marks the latest active transaction undone and rolls back stock + udhaar."""
    res = (
        supabase_client.table("transactions")
        .select("*")
        .eq("is_undone", False)
        .order("id", desc=True)
        .limit(1)
        .execute()
    )
    if not res.data:
        return False

    tx = res.data[0]
    tx_id = tx["id"]
    req_id = tx.get("request_id")
    item_name = tx.get("item_name")
    qty = float(tx.get("qty") or 0)
    amount = float(tx.get("total_amount") or 0)
    payment_type = tx.get("payment_type")
    customer_name = tx.get("customer_name")

    # 1. Mark transaction undone
    supabase_client.table("transactions").update({"is_undone": True}).eq("id", tx_id).execute()

    # 2. Restore stock in `products`
    if item_name and qty:
        prod_res = supabase_client.table("products").select("*").ilike("name", item_name).execute()
        if prod_res.data:
            prod = prod_res.data[0]
            restored_qty = float(prod["stock_qty"]) + qty
            supabase_client.table("products").update({"stock_qty": restored_qty}).eq("id", prod["id"]).execute()

    # 3. Roll back `udhaar_entries` and `customers.udhaar_balance`
    if payment_type == "udhaar" and customer_name and customer_name != "Walk-in":
        if req_id:
            supabase_client.table("udhaar_entries").update({"is_undone": True}).eq("request_id", req_id).execute()
        else:
            u_res = (
                supabase_client.table("udhaar_entries")
                .select("id")
                .eq("customer_name", customer_name)
                .eq("is_undone", False)
                .order("id", desc=True)
                .limit(1)
                .execute()
            )
            if u_res.data:
                supabase_client.table("udhaar_entries").update({"is_undone": True}).eq("id", u_res.data[0]["id"]).execute()

        cust_res = supabase_client.table("customers").select("*").ilike("name", customer_name).execute()
        if cust_res.data:
            cust = cust_res.data[0]
            new_bal = max(0, float(cust["udhaar_balance"]) - amount)
            supabase_client.table("customers").update({"udhaar_balance": new_bal}).eq("id", cust["id"]).execute()

    return True


# --- 2. AI ACTION BAR ---
user_command = st.text_input(
    "Type a store update (e.g., 'Ramesh took 2kg Sugar on udhaar' or 'Sold 3 Parle-G for cash'):"
)

if "parsed_preview" not in st.session_state:
    st.session_state.parsed_preview = None
if "used_model" not in st.session_state:
    st.session_state.used_model = ""

if st.button("Process with AI") and user_command:
    with st.spinner("AI is parsing your update..."):
        prompt = f"""
        You are ShopSaathi, a kirana store assistant. Convert this user message into strictly valid JSON.
        Available products: Sugar, Rice, Sunflower Oil, Parle-G, Milk.
        Return ONLY JSON with these keys:
        - "item": exact product name from list
        - "qty": number
        - "payment_type": "cash", "upi", or "udhaar"
        - "customer": customer name if mentioned, else "Walk-in"

        User message: "{user_command}"
        """
        response = None
        last_error = None
        used_model = ""

        for model_name in ("gemini-3.5-flash-lite", "gemini-3.8-flash"):
            for attempt in range(2):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                        ),
                    )
                    used_model = model_name
                    break
                except APIError as e:
                    last_error = e
                    if getattr(e, "code", None) in (503, 429, 500) and attempt == 0:
                        time.sleep(1.5)
                        continue
                    break
                except Exception as e:
                    last_error = e
                    break
            if response is not None:
                break

        if response is None or not response.text:
            if last_error is not None:
                st.error(f"Gemini error: {last_error}")
            st.warning("AI is busy right now—click **Process with AI** again in a moment.")
            st.stop()

        try:
            data = json.loads(response.text)
        except json.JSONDecodeError:
            st.warning("AI returned an unexpected format—please click **Process with AI** again.")
            st.stop()

        prod_res = supabase.table("products").select("*").ilike("name", data["item"]).execute()
        unit_price = prod_res.data[0]["price"] if prod_res.data else 0
        item_name = prod_res.data[0]["name"] if prod_res.data else data["item"]

        st.session_state.pending_shopsaathi_entry = None
        st.session_state.parsed_preview = {
            "tx_type": "sale",
            "item_name": item_name,
            "qty": float(data["qty"]),
            "amount": float(unit_price) * float(data["qty"]),
            "payment_mode": data.get("payment_type", "cash"),
            "customer_name": data.get("customer", "Walk-in"),
        }
        st.session_state.used_model = used_model

render_confirm_card(
    parsed_dict=st.session_state.parsed_preview,
    model_used=st.session_state.used_model,
    raw_input=user_command,
    on_save=save_to_supabase,
)

st.divider()

# --- 3. LIVE DASHBOARD ---
products = supabase.table("products").select("*").order("id").execute().data
customers = supabase.table("customers").select("*").order("id").execute().data
txns = supabase.table("transactions").select("*").order("id", desc=True).execute().data
try:
    udhaar_rows = supabase.table("udhaar_entries").select("*").execute().data
except Exception:
    udhaar_rows = []

txns_for_summary = [
    {
        "amount": t.get("total_amount", 0),
        "payment_mode": t.get("payment_type", "cash"),
        "tx_type": "sale",
        "is_undone": t.get("is_undone", False),
    }
    for t in txns
    if not t.get("is_undone", False)
]
render_daily_summary(txns_for_summary)

if st.button("↩️ Undo Last Sale"):
    if undo_last_sale(supabase):
        st.success("Last transaction undone.")
        st.rerun()
    else:
        st.info("Nothing to undo.")

col1, col2 = st.columns(2)

with col1:
    st.subheader("📦 Live Inventory")
    st.dataframe(products, use_container_width=True)
    inv_for_export = [
        {
            "item_name": p.get("name"),
            "stock_qty": p.get("stock_qty", 0),
            "reorder_level": p.get("reorder_level", 5),
            "unit_price": p.get("price", 0),
        }
        for p in products
    ]
    render_restock_export(inv_for_export)

with col2:
    st.subheader("💳 Customer Udhaar")
    st.dataframe(customers, use_container_width=True)
    render_udhaar_section(supabase, udhaar_rows)

st.subheader("🧾 Recent Transactions")
st.dataframe(txns, use_container_width=True)