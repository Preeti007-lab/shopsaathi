"""Multi-page UI shell and styling for ShopSaathi."""

from __future__ import annotations

import json
from typing import Any, Callable, Optional

import streamlit as st

PAGES = [
    "🏠 Home",
    "✨ AI Billing",
    "📦 Inventory",
    "💳 Udhaar",
    "🧾 Transactions",
    "⚙️ Demo Settings",
]


def inject_shop_theme() -> None:
    st.markdown(
        """
        <style>
            .block-container { padding-top: 1.35rem; padding-bottom: 2.5rem; }
            .hero-card {
                background: linear-gradient(135deg, #fff7e6 0%, #eefaf3 100%);
                border: 1px solid #e5dcc5;
                border-radius: 16px;
                padding: 1.4rem 1.65rem;
                margin-bottom: 1.15rem;
            }
            .hero-title { font-size: 1.7rem; font-weight: 700; color: #101828; margin: 0 0 0.3rem 0; }
            .hero-sub { font-size: 0.96rem; color: #475467; margin: 0; }
            .status-pill {
                display: inline-block;
                padding: 0.22rem 0.65rem;
                border-radius: 999px;
                font-size: 0.78rem;
                font-weight: 600;
                background: #e7f6ec;
                color: #166534;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_shop_ui(
    *,
    supabase_client: Any,
    products: list[dict[str, Any]],
    customers: list[dict[str, Any]],
    txns: list[dict[str, Any]],
    udhaar_rows: list[dict[str, Any]],
    txns_for_summary: list[dict[str, Any]],
    parse_fn: Callable[[str], None],
    save_fn: Callable[[dict[str, Any]], None],
    undo_fn: Callable[[Any], bool],
    render_confirm_card_fn: Callable[..., Any],
    render_daily_summary_fn: Callable[..., Any],
    render_restock_export_fn: Callable[..., Any],
    render_udhaar_section_fn: Callable[..., Any],
    add_customer_fn: Optional[Callable[[str, str], None]] = None,
    reset_demo_fn: Optional[Callable[[], None]] = None,
) -> None:
    inject_shop_theme()

    if "shopsaathi_page" not in st.session_state:
        st.session_state.shopsaathi_page = PAGES[0]

    with st.sidebar:
        st.markdown("## 🛒 ShopSaathi")
        st.caption("AI Kirana Copilot")
        selected = st.radio(
            "Navigation",
            PAGES,
            index=PAGES.index(st.session_state.shopsaathi_page),
            label_visibility="collapsed",
        )
        st.session_state.shopsaathi_page = selected
        st.divider()
        st.markdown('<span class="status-pill">Supabase Connected</span>', unsafe_allow_html=True)
        st.markdown("###")
        if st.button("↩️ Undo Last Sale", use_container_width=True):
            if undo_fn(supabase_client):
                st.success("Last transaction undone.")
                st.rerun()
            else:
                st.info("Nothing to undo.")

    page = st.session_state.shopsaathi_page

    if page == "🏠 Home":
        st.markdown(
            """
            <div class="hero-card">
                <div class="hero-title">ShopSaathi — AI Kirana Assistant</div>
                <p class="hero-sub">Fast billing, real-time stock alerts, Udhaar ledger, and one-click rollback.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        render_daily_summary_fn(txns_for_summary)
        st.markdown("###")
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("📦 Low-Stock Watch")
            low_stock = [
                p for p in products
                if float(p.get("stock_qty", 0) or 0) <= float(p.get("reorder_level", 5) or 5)
            ]
            st.dataframe(low_stock or products, use_container_width=True, hide_index=True)
        with c2:
            st.subheader("💳 Pending Udhaar")
            pending = sorted(
                [c for c in customers if float(c.get("udhaar_balance", 0) or 0) > 0],
                key=lambda c: float(c.get("udhaar_balance", 0) or 0),
                reverse=True,
            )
            st.dataframe(pending or customers, use_container_width=True, hide_index=True)
        if st.button("✨ Go to AI Billing", type="primary"):
            st.session_state.shopsaathi_page = "✨ AI Billing"
            st.rerun()

    elif page == "✨ AI Billing":
        st.subheader("AI Billing")
        user_command = st.text_input(
            "Type a store update (e.g., 'Ramesh took 2kg Sugar on udhaar' or 'Sold 3 Parle-G for cash'):"
        )
        if st.button("Process with AI", type="primary", disabled=not user_command.strip()):
            parse_fn(user_command.strip())

        render_confirm_card_fn(
            parsed_dict=st.session_state.get("parsed_preview"),
            model_used=st.session_state.get("used_model", ""),
            raw_input=user_command,
            on_save=save_fn,
        )

        if st.session_state.get("parsed_preview"):
            with st.expander("Technical Details"):
                st.code(json.dumps(st.session_state["parsed_preview"], indent=2), language="json")

    elif page == "📦 Inventory":
        st.subheader("Live Inventory")
        query = st.text_input("Filter items", placeholder="Sugar, Rice, Milk...")
        filtered = [
            p for p in products
            if not query.strip() or query.lower() in str(p.get("name", "")).lower()
        ]
        st.dataframe(filtered, use_container_width=True, hide_index=True)
        inv_for_export = [
            {
                "item_name": p.get("name"),
                "stock_qty": p.get("stock_qty", 0),
                "reorder_level": p.get("reorder_level", 5),
                "unit_price": p.get("price", 0),
            }
            for p in products
        ]
        render_restock_export_fn(inv_for_export)

    elif page == "💳 Udhaar":
        st.subheader("Customer Udhaar")
        st.dataframe(customers, use_container_width=True, hide_index=True)
        render_udhaar_section_fn(supabase_client, udhaar_rows)

    elif page == "🧾 Transactions":
        st.subheader("Recent Transactions")
        mode = st.selectbox("Payment Mode", ["All", "cash", "upi", "udhaar"])
        show_undone = st.checkbox("Include undone rows", value=True)
        rows = txns
        if mode != "All":
            rows = [r for r in rows if r.get("payment_type") == mode]
        if not show_undone:
            rows = [r for r in rows if not r.get("is_undone", False)]
        st.dataframe(rows, use_container_width=True, hide_index=True)

    elif page == "⚙️ Demo Settings":
        st.subheader("Demo Settings")
        if add_customer_fn:
            with st.form("add_customer_form", clear_on_submit=True):
                name = st.text_input("Customer Name")
                phone = st.text_input("Phone (optional)")
                if st.form_submit_button("Add Customer") and name.strip():
                    add_customer_fn(name.strip(), phone.strip())
                    st.success(f"Added {name.strip()}.")
                    st.rerun()
        if reset_demo_fn:
            armed = st.checkbox("Confirm reset of demo transactions and balances.")
            if st.button("Reset Demo Data", disabled=not armed):
                reset_demo_fn()
                st.success("Demo data reset.")
                st.rerun()