"""Show sale-history changes, optional matched EPC details and repayment scenarios.

The data services enforce release and address identity. This view keeps the
recorded sale, historical price change and editable borrowing scenario labelled
separately, so a visitor can see which numbers come from evidence or assumptions.
"""

from decimal import Decimal

import streamlit as st

from .dashboard_charts import percentage, pounds
from .dashboard_data import DashboardDataError
from .epc_data import match_certificate
from .home_insights import monthly_payment, price_changes, recorded_date


def show_epc(signature, key, address, latest):
    """Display a measured size only after an exact, date-appropriate EPC match."""
    st.subheader("Property size and energy performance")
    try:
        match = match_certificate(signature, key, address, recorded_date(latest["sale_date"]))
    except DashboardDataError:
        st.info("The local EPC evidence needs updating before property measurements can be shown.")
        return
    if match is None:
        st.caption("No matched EPC certificate dated on or before this sale is available. "
                   "Floor area, energy rating and price per square metre need that evidence.")
        return
    area = match["floor_area_m2"]
    size, energy, unit_price = st.columns(3)
    size.metric("Recorded floor area", f"{area:,.1f} m²")
    energy.metric("EPC energy rating", match["energy_rating"] or "Unavailable")
    unit_price.metric("Last sale price per m²", pounds(Decimal(str(latest["price_gbp"])) / area))
    st.caption(f"Certificate inspection: {match['inspected_on']} · exact recorded-address match. "
               "The property's size or condition may have changed. "
               f"[EPC data source]({match['source_url']})")


def show_history_changes(history):
    """Include losses and explain sparse or ambiguous endpoints without guessing."""
    st.subheader("Price change over this home's recorded history")
    change = price_changes(history)
    if change["status"] != "Available":
        st.caption(change["status"])
        return
    nominal, real, nominal_yearly, real_yearly = st.columns(4)
    nominal.metric("Nominal price change", pounds(change["nominal_change_gbp"]))
    real.metric("Real price change", pounds(change["real_change_gbp"]))
    nominal_yearly.metric("Annualised nominal change", percentage(change["nominal_annual_pct"]))
    real_yearly.metric("Annualised real change", percentage(change["real_annual_pct"]))
    st.caption(
        f"{change['first_sale_date']:%d %b %Y} to {change['last_sale_date']:%d %b %Y} · "
        f"{change['holding_years']:.1f} years between recorded sales. "
        "Real amounts use March 2026 pounds. Price changes exclude renovation costs, rent, "
        "taxes and buying or selling fees."
    )


def show_home_insights(signature, population, key, address):
    """Load only the selected home's details and return its geography for context."""
    from .buyer_tools import home_details

    try:
        history = home_details(signature, population, key, address)
    except DashboardDataError as error:
        st.info(str(error))
        return None
    if not history:
        return None
    show_history_changes(history)
    show_epc(signature, key, address, history[0])
    return history[0]


def show_repayments(price, key="home"):
    """Let the visitor edit the rate and term instead of implying a lender offer."""
    st.subheader("Illustrative monthly mortgage repayments")
    deposit, rate, term = st.columns(3)
    deposit_percent = deposit.number_input("Repayment deposit (%)", 0.0, 100.0, 10.0, 1.0, key=f"{key}_repayment_deposit")
    annual_rate = rate.number_input("Mortgage interest rate (%)", 0.0, 25.0, 5.0, 0.1, key=f"{key}_repayment_rate")
    years = term.number_input("Mortgage term (years)", 1, 50, 25, 1, key=f"{key}_repayment_term")
    payment = monthly_payment(price, deposit_percent, annual_rate, years)
    st.metric("Illustrative monthly repayment", pounds(payment))
    st.caption(f"Based on {pounds(price)}, a {deposit_percent:g}% deposit, a {years}-year repayment "
               f"mortgage and a constant {annual_rate:g}% annual rate. The initial 5% rate is an editable "
               "scenario assumption. Fees, insurance and other ownership costs are excluded.")
