import csv
import io
import uuid
from urllib.parse import quote
import streamlit as st


def render_confirm_card(parsed_dict: dict, model_used: str, raw_input: str, on_save):
    """Render an editable preview card before writing to Supabase."""
    key = "pending_shopsaathi_entry"
    if key not in st.session_state:
        st.session_state[key] = None

    if parsed_dict is not None and st.session_state[key] is None:
        st.session_state[key] = {
            "request_id": str(uuid.uuid4()),
            "raw_input": raw_input,
            "model_used": model_used,
            **parsed_dict,
        }

    entry = st.session_state[key]
    if not entry:
        return

    with st.container(border=True):
        st.subheader("Confirm Before Saving")
        c1, c2, c3 = st.columns(3)
        entry["tx_type"] = c1.selectbox(
            "Type",
            ["sale", "restock", "expense"],
            index=["sale", "restock", "expense"].index(entry.get("tx_type", "sale")),
            key="confirm_tx_type",
        )
        entry["item_name"] = c2.text_input("Item", value=entry.get("item_name", ""), key="confirm_item")
        entry["payment_mode"] = c3.selectbox(
            "Payment",
            ["cash", "upi", "udhaar"],
            index=["cash", "upi", "udhaar"].index(entry.get("payment_mode", "cash")),
            key="confirm_mode",
        )

        q1, q2, q3 = st.columns(3)
        entry["qty"] = q1.number_input("Qty", value=float(entry.get("qty", 1)), min_value=0.0, key="confirm_qty")
        entry["amount"] = q2.number_input("Amount (₹)", value=float(entry.get("amount", 0)), min_value=0.0, key="confirm_amt")
        entry["customer_name"] = q3.text_input("Customer", value=entry.get("customer_name") or "", key="confirm_cust")

        b1, b2 = st.columns(2)
        if b1.button("Confirm & Save", type="primary", key="confirm_save_btn"):
            on_save(entry)
            st.session_state[key] = None
            st.rerun()
        if b2.button("Discard", key="confirm_discard_btn"):
            st.session_state[key] = None
            st.rerun()


def render_daily_summary(transactions: list[dict]):
    """Show Cash, UPI, and Udhaar totals for non-undone sales."""
    active = [t for t in transactions if not t.get("is_undone") and t.get("tx_type") == "sale"]
    cash = sum(float(t.get("amount", 0)) for t in active if t.get("payment_mode") == "cash")
    upi = sum(float(t.get("amount", 0)) for t in active if t.get("payment_mode") == "upi")
    udhaar = sum(float(t.get("amount", 0)) for t in active if t.get("payment_mode") == "udhaar")

    m1, m2, m3 = st.columns(3)
    m1.metric("Cash Sales", f"₹{cash:.0f}")
    m2.metric("UPI Sales", f"₹{upi:.0f}")
    m3.metric("Udhaar Sales", f"₹{udhaar:.0f}")


def build_whatsapp_reminder(customer: str, balance: float, lang: str = "en") -> str:
    templates = {
        "en": f"Namaste {customer}, your pending udhaar balance at ShopSaathi is ₹{balance:.0f}. Please pay when convenient.",
        "hi": f"नमस्ते {customer}, आपका बकाया उधार ₹{balance:.0f} है। सुविधा अनुसार भुगतान कर दें।",
        "kn": f"ನಮಸ್ತೆ {customer}, ನಿಮ್ಮ ಬಾಕಿ ಉಧಾರ್ ಮೊತ್ತ ₹{balance:.0f}. ಅನುಕೂಲವಾದಾಗ ಪಾವತಿಸಿ.",
    }
    msg = templates.get(lang, templates["en"])
    return f"https://wa.me/?text={quote(msg)}"


def render_udhaar_section(sb, udhaar_rows: list[dict]):
    """Compute balances, record repayments, and generate WhatsApp links."""
    balances: dict[str, float] = {}
    for row in udhaar_rows:
        if row.get("is_undone"):
            continue
        name = row["customer_name"]
        amt = float(row["amount"])
        balances[name] = balances.get(name, 0.0) + (amt if row["entry_type"] == "credit" else -amt)

    due = [{"customer": k, "balance_due": round(v, 2)} for k, v in balances.items() if v > 0]
    if not due:
        st.info("No pending udhaar balances.")
        return

    st.dataframe(due, use_container_width=True)

    lang = st.selectbox("Reminder Language", ["en", "hi", "kn"], key="wa_lang")
    selected_cust = st.selectbox("Customer for Reminder", [d["customer"] for d in due], key="wa_cust")
    selected_bal = next(d["balance_due"] for d in due if d["customer"] == selected_cust)
    st.link_button("Open WhatsApp Reminder", build_whatsapp_reminder(selected_cust, selected_bal, lang))

    with st.form("udhaar_repay_form"):
        amt = st.number_input("Repayment Amount (₹)", min_value=1.0, step=10.0)
        mode = st.selectbox("Payment Mode", ["cash", "upi"])
        if st.form_submit_button("Record Repayment"):
            sb.table("udhaar_entries").insert({
                "request_id": str(uuid.uuid4()),
                "customer_name": selected_cust,
                "amount": float(amt),
                "entry_type": "payment",
                "payment_mode": mode,
                "note": "Repayment",
                "is_undone": False,
            }).execute()
            st.rerun()


def render_restock_export(inventory: list[dict]):
    """Highlight low-stock items and export them to CSV."""
    low = [i for i in inventory if float(i.get("stock_qty", 0)) <= float(i.get("reorder_level", 5))]
    if low:
        st.warning(f"{len(low)} item(s) at or below reorder level.")

    buf = io.StringIO()
    cols = ["item_name", "stock_qty", "reorder_level", "unit_price"]
    writer = csv.DictWriter(buf, fieldnames=cols)
    writer.writeheader()
    for row in low:
        writer.writerow({c: row.get(c) for c in cols})

    st.download_button(
        "Download Restock CSV",
        data=buf.getvalue(),
        file_name="shopsaathi_restock.csv",
        mime="text/csv",
    )


def undo_last_sale(sb) -> bool:
    """Soft-undo the most recent active transaction and linked udhaar row."""
    rows = (
        sb.table("transactions")
        .select("id, request_id")
        .eq("is_undone", False)
        .order("id", desc=True)
        .limit(1)
        .execute()
        .data
    )
    if not rows:
        return False
    row = rows[0]
    sb.table("transactions").update({"is_undone": True}).eq("id", row["id"]).execute()
    if row.get("request_id"):
        sb.table("udhaar_entries").update({"is_undone": True}).eq("request_id", row["request_id"]).execute()
    return True