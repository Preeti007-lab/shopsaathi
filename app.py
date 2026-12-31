import os
import json
import streamlit as st
from dotenv import load_dotenv
from supabase import create_client
from google import genai
from google.genai import types
import time
from google.genai.errors import APIError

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

# --- 2. AI ACTION BAR ---
user_command = st.text_input(
    "Type a store update (e.g., 'Ramesh took 2kg Sugar on udhaar' or 'Sold 3 Parle-G for cash'):"
)

if st.button("Process with AI") and user_command:
    with st.spinner("AI is updating your store..."):
        prompt = f"""
        You are ShopSaathi, a kirana store assistant. Convert this user message into strictly valid JSON.
        Available products: Sugar, Rice, Sunflower Oil, Parle-G, Milk.
        Return ONLY JSON with these keys:
        - "item": exact product name from list
        - "qty": number
        - "payment_type": "cash" or "udhaar"
        - "customer": customer name if mentioned, else "Walk-in"

        User message: "{user_command}"
        """
        response = None
        last_error = None

        for model_name in("gemini-2.5-flash-lite", "gemini-2.5-flash"):
          for attempt in range(2):
             try:
                response = client.models.generate_content(
                 model=model_name,
                 contents=prompt,
                 config=
types.GenerateContentConfig(
                    response_mime_type="application/json",
                  ),
                )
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
            
        # Find product in database
        prod_res = supabase.table("products").select("*").ilike("name", data["item"]).execute()
        if prod_res.data:
            product = prod_res.data[0]
            new_qty = product["stock_qty"] - data["qty"]
            total_cost = product["price"] * data["qty"]

            # Update stock
            supabase.table("products").update({"stock_qty": new_qty}).eq("id", product["id"]).execute()

            # Log transaction
            supabase.table("transactions").insert({
                "item_name": product["name"],
                "qty": data["qty"],
                "total_amount": total_cost,
                "payment_type": data["payment_type"],
                "customer_name": data["customer"]
            }).execute()

            # Update customer udhaar if needed
            if data["payment_type"] == "udhaar" and data["customer"] != "Walk-in":
                cust_res = supabase.table("customers").select("*").ilike("name", data["customer"]).execute()
                if cust_res.data:
                    cust = cust_res.data[0]
                    new_bal = cust["udhaar_balance"] + total_cost
                    supabase.table("customers").update({"udhaar_balance": new_bal}).eq("id", cust["id"]).execute()

            st.success(f"Done! Logged {data['qty']} {product['unit']} of {product['name']} (₹{total_cost}, {data['payment_type']}) for {data['customer']}.")
        else:
            st.error(f"Product '{data['item']}' not found in store.")

st.divider()

# --- 3. LIVE DASHBOARD ---
col1, col2 = st.columns(2)

with col1:
    st.subheader("📦 Live Inventory")
    products = supabase.table("products").select("*").execute().data
    st.dataframe(products, use_container_width=True)

with col2:
    st.subheader("💳 Customer Udhaar")
    customers = supabase.table("customers").select("*").execute().data
    st.dataframe(customers, use_container_width=True)

st.subheader("🧾 Recent Transactions")
txns = supabase.table("transactions").select("*").order("created_at", desc=True).execute().data
st.dataframe(txns, use_container_width=True)