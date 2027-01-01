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
    undo_last_sale,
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
                except Exception as e:
                    last_error = e
                    if getattr(e, "code", None) in (503, 429, 500) and attempt == 0:
                        time.sleep(1.5)
                        continue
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

        # Look up price so the preview card shows the right amount
        prod_res = supabase.table("products").select("*").ilike("name", data["item"]).execute()
        unit_price = prod_res.data[0]["price"] if prod_res.data else 0
        item_name = prod_res.data[0]["name"] if prod_res.data else data["item"]

        # Map your Gemini JSON keys to what render_confirm_card expects
        st.session_state.pending_shopsaathi_entry = None  # reset any old card
        st.session_state.parsed_preview = {
            "tx_type": "sale",
            "item_name": item_name,
            "qty": float(data["qty"]),
            "amount": float(unit_price) * float(data["qty"]),
            "payment_mode": data.get("payment_type", "cash"),
            "customer_name": data.get("customer", "Walk-in"),
        }
        st.session_state.used_model = used_model

# Render confirm card OUTSIDE the button block so edits survive reruns
render_confirm_card(
    parsed_dict=st.session_state.parsed_preview,
    model_used=st.session_state.used_model,
    raw_input=user_command,
    on_save=save_to_supabase,
)

st.divider()

# --- 3. LIVE DASHBOARD ---
products = supabase.table("products").select("*").execute().data
customers = supabase.table("customers").select("*").execute().data
txns = supabase.table("transactions").select("*").order("created_at", desc=True).execute().data
udhaar_rows = supabase.table("udhaar_entries").select("*").execute().data

# Daily Summary + Undo
# Map your `transactions` columns (`total_amount`, `payment_type`) for render_daily_summary
txns_for_summary = [
    {
        "amount": t.get("total_amount", 0),
        "payment_mode": t.get("payment_type", "cash"),
        "tx_type": "sale",
        "is_undone": t.get("is_undone", False),
    }
    for t in txns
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
    # Map `products` columns for render_restock_export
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