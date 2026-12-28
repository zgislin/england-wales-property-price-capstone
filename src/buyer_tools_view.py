"""Help visitors inspect recorded local sales before comparing homes or budgets.

The database layer owns eligibility, exact postcode boundaries and aggregation.
This module gives those results clear labels. Forms run a query only when a
visitor submits their filters, and saved results retain the filters that produced
them. Changing the release, reporting population or selected home never reuses
results from a different context.
"""

import pandas as pd
import streamlit as st

from . import buyer_tools
from .dashboard_charts import percentage, pounds
from .dashboard_data import DashboardDataError, LOW_VOLUME, POPULATIONS
from .postcode_analysis import FIRST_YEAR, LAST_YEAR

PROPERTY_TYPES = {
    "ALL": "All residential types", "D": "Detached", "S": "Semi-detached",
    "T": "Terraced", "F": "Flat or maisonette",
}
SCOPE_LEVELS = {
    "district": "Postcode district", "sector": "Postcode sector", "postcode": "Full postcode",
}
COMPARISON_GROUPS = {
    "new_build": {"Y": "New build", "N": "Existing home", "UNKNOWN": "Unknown new-build status"},
    "tenure": {"F": "Freehold", "L": "Leasehold", "UNKNOWN": "Unknown tenure"},
}


def export_table(frame, name):
    """Download exactly the labelled rows on screen, including pound symbols."""
    st.dataframe(frame, hide_index=True, width="stretch")
    st.download_button(
        "Download table (.csv)", frame.to_csv(index=False).encode("utf-8-sig"),
        f"{name}.csv", "text/csv", key=f"buyer_export_{name}",
    )


def budget_share(count, total):
    """Leave an empty denominator unavailable rather than reporting zero demand."""
    return percentage(100 * count / total) if total else "Unavailable"


def show_group_comparisons(rows, budget):
    """Compare groups within identical filters without implying a causal premium.

    Unknown classifications remain visible. Small groups also remain visible,
    with their counts, so the visitor can judge the amount of supporting evidence.
    """
    st.subheader("New-build and tenure comparisons")
    st.caption(
        "These groups use the same postcode, years, reporting population and property-type filters. "
        "Price differences describe the homes that sold; size and condition can differ between groups."
    )
    for dimension, title in (("new_build", "New versus existing homes"), ("tenure", "Freehold versus leasehold")):
        groups = [row for row in rows if row["dimension"] == dimension]
        if not groups:
            continue
        st.markdown(f"**{title}**")
        display = []
        for row in groups:
            display.append({
                "Group": COMPARISON_GROUPS[dimension][row["group_key"]],
                "Recorded sales": row["count"], "Median price": pounds(row["median_gbp"]),
                "At or below budget": row["within_budget_count"],
                "Share at or below budget": budget_share(row["within_budget_count"], row["count"]),
                "Evidence": "Low volume" if row["count"] < LOW_VOLUME else "30 or more sales",
            })
        export_table(pd.DataFrame(display), f"budget_{dimension}")
    if not rows:
        st.info("No new-build or tenure groups have recorded sales for these filters.")
    st.caption(f"Budget threshold: {pounds(budget)}. Groups with fewer than {LOW_VOLUME} sales are labelled low volume.")


def show_budget_results(summary, request, population):
    """Keep the queried filters beside exact counts, quartiles and annual results."""
    st.subheader("Recorded sales within your budget")
    st.caption(
        f"{SCOPE_LEVELS[request['level']]} {summary['scope_label']} · {request['start_year']}–{request['end_year']} · "
        f"{POPULATIONS[population]} · {PROPERTY_TYPES[request['property_type']]} · "
        f"Budget {pounds(request['budget'])}"
    )
    total, within = summary["count"], summary["within_budget_count"]
    count_panel, within_panel, share_panel = st.columns(3)
    count_panel.metric("Recorded residential sales", f"{total:,}")
    within_panel.metric("Sales at or below budget", f"{within:,}")
    share_panel.metric("Share at or below budget", percentage(summary["within_budget_pct"]))
    if not total:
        st.info("No eligible recorded sales match these filters. Try a wider postcode scope or more years.")
        return
    st.caption(
        f"Observed sale dates: {summary['first_sale_date']} to {summary['last_sale_date']}. "
        "All prices are nominal amounts paid at the sale date."
    )
    if total < LOW_VOLUME:
        st.warning(f"Only {total:,} sales support these results. Price ranges can be unstable with fewer than {LOW_VOLUME} sales.")

    st.subheader("Local recorded price range")
    measures = (
        ("Lowest", "min_gbp"), ("Lower quartile (25%)", "q1_gbp"),
        ("Median (50%)", "median_gbp"), ("Upper quartile (75%)", "q3_gbp"),
        ("Highest", "max_gbp"),
    )
    prices = [{"Measure": label, "Recorded price": pounds(summary[field])} for label, field in measures]
    export_table(pd.DataFrame(prices), "budget_price_range")
    st.caption("The lower and upper quartiles bound the middle 50% of recorded sale prices.")

    annual = []
    for row in summary.get("by_year", []):
        annual.append({
            "Sale year": row["sale_year"], "Recorded sales": row["count"],
            "At or below budget": row["within_budget_count"],
            "Share at or below budget": budget_share(row["within_budget_count"], row["count"]),
            "Median price": pounds(row["median_gbp"]),
        })
    if annual:
        st.subheader("Budget coverage by sale year")
        export_table(pd.DataFrame(annual), "budget_by_year")
    show_group_comparisons(summary.get("comparisons", []), request["budget"])


def show_budget(signature, population):
    """Submit one exact local scope and retain the last successful result.

    A district search here deliberately means only that district. The broader
    literal-prefix search remains available in Find a home. This distinction
    avoids mixing district LS1 with districts LS10 through LS19 in statistics.
    """
    st.header("Budget explorer")
    st.caption(
        "Explore completed residential sales from the validated 1995–2025 release. "
        "The figures describe historical transactions and do not count homes currently for sale."
    )
    with st.form("buyer_budget_form"):
        scope_panel, postcode_panel = st.columns(2)
        level = scope_panel.selectbox("Budget postcode scope", list(SCOPE_LEVELS), format_func=SCOPE_LEVELS.get)
        value = postcode_panel.text_input("Budget postcode", value="LS1", max_chars=12,
                                          help="District: LS1. Sector: LS1 1. Full postcode: LS1 1AA.")
        st.caption("Exact district LS1 excludes LS10–LS19. Choose sector or full postcode for a narrower comparison.")
        years = st.slider("Budget sale years", FIRST_YEAR, LAST_YEAR, (LAST_YEAR - 4, LAST_YEAR))
        type_panel, budget_panel = st.columns(2)
        property_type = type_panel.selectbox("Budget property type", list(PROPERTY_TYPES), format_func=PROPERTY_TYPES.get)
        budget = budget_panel.number_input("Maximum purchase budget (£)", min_value=1,
                                            max_value=10**12, value=250000, step=10000)
        submitted = st.form_submit_button("Explore recorded sales")

    result_key = "buyer_budget_result"
    context = (signature, population)
    if submitted:
        # Clear before querying so a failed new request cannot leave old figures
        # underneath the newly submitted filters.
        st.session_state.pop(result_key, None)
        if not buyer_tools.parse_scope(level, value):
            st.warning("Enter a valid postcode matching the selected district, sector or full-postcode scope.")
            return
        request = {"level": level, "value": value, "start_year": years[0], "end_year": years[1],
                   "property_type": property_type, "budget": budget}
        try:
            with st.spinner("Reading recorded local sales…"):
                summary = buyer_tools.budget_summary(signature, level, value, population, *years, property_type, budget)
        except DashboardDataError as error:
            st.error(str(error))
            return
        st.session_state[result_key] = {"context": context, "request": request, "summary": summary}
    saved = st.session_state.get(result_key)
    if saved and saved["context"] == context:
        show_budget_results(saved["summary"], saved["request"], population)
    else:
        st.info("Choose your postcode, years and budget, then select Explore recorded sales.")


def home_label(row):
    """Include the flat/unit and full postcode when presenting comparable homes."""
    postcode = row["postcode"]
    return ", ".join(part for part in (
        row["unit"], row["house"], row["street"], f"{postcode[:-3]} {postcode[-3:]}",
    ) if part)


def show_comparable_results(result):
    """Show each returned home's latest eligible sale without reordering matches."""
    if result["subject_type"] is None:
        st.info("The selected home has no unambiguous residential property type at this cutoff, so comparable sales cannot be matched.")
        return
    st.caption(
        f"Postcode district {result['scope_label']} · {result['start_year']}–{result['end_year']} · "
        f"Matched property type: {PROPERTY_TYPES[result['subject_type']]}"
    )
    st.metric("Matching homes with recorded sales", f"{result['candidate_count']:,}")
    rows = result["rows"]
    if not rows:
        st.info("No other homes match this property type and sale period in the postcode district.")
        return
    st.caption(
        f"Showing {len(rows):,} of {result['candidate_count']:,} matching homes, with one latest eligible sale per recorded address. "
        "The selected home is excluded. Size, condition and renovations are not matched."
    )
    display = []
    for row in rows:
        display.append({
            "Home": home_label(row), "Sale date": str(row["sale_date"]),
            "Price paid": pounds(row["price_gbp"]), "Property type": PROPERTY_TYPES[row["property_type"]],
            "Location match": row["match_scope"],
        })
    export_table(pd.DataFrame(display), "recent_comparable_sales")


def show_comparables(signature, population, key, address):
    """Read comparable sales only after the visitor submits a bounded time window.

    Store the complete selected address, including its unit, with the result.
    Moving to another flat or population must never display the previous home's
    comparisons. Historical cutoff years stay within the approved release.
    """
    st.subheader("Recent comparable sales")
    st.caption(
        "Compare other homes with the same recorded residential property type in this exact postcode district. "
        "Each result identifies whether it shares the selected home's full postcode."
    )
    with st.form("buyer_comparables_form"):
        year_panel, window_panel = st.columns(2)
        end_year = year_panel.selectbox("Comparable sales through year", list(range(FIRST_YEAR, LAST_YEAR + 1)),
                                        index=LAST_YEAR - FIRST_YEAR)
        lookback = window_panel.selectbox("Look-back period (years)", (1, 2, 3, 5, 10), index=2)
        submitted = st.form_submit_button("Find comparable sales")
    result_key = "buyer_comparables_result"
    context = (signature, population, key, tuple(address))
    if submitted:
        st.session_state.pop(result_key, None)
        try:
            with st.spinner("Finding recent recorded sales…"):
                result = buyer_tools.comparables(signature, key, address, population, end_year, lookback)
        except DashboardDataError as error:
            st.error(str(error))
            return
        st.session_state[result_key] = {"context": context, "result": result}
    saved = st.session_state.get(result_key)
    if saved and saved["context"] == context:
        show_comparable_results(saved["result"])
    else:
        st.info("Choose a sale period, then select Find comparable sales.")
