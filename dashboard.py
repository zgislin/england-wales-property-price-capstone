"""Streamlit entry point for the property market dashboard."""

import logging
from math import ceil

import pandas as pd
import plotly.express as px
import streamlit as st

from src.dashboard_charts import (
    PALETTE, PRICE_COLOURS, PRICE_LABELS, annual_rows, compare, percentage, pounds, price_points, style, trend,
)
from src.dashboard_data import DashboardDataError, LOW_VOLUME, POPULATIONS, live_signature, load_release
from src.business_validation import growth
from src import postcode_analysis as postcode
from src import property_sales
from src import market_map

TITLE = "England & Wales Property Market Intelligence"
PAGES = ("National overview", "Regions and countries", "Property types",
         "Postcode exploration", "Housing market map", "Data quality and methodology")
LOG = logging.getLogger(__name__)
LAYOUT = """
<style>
[data-testid="stMainBlockContainer"] {max-width: 1500px; padding-top: 2.4rem; padding-bottom: 2rem;}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] {gap: .65rem;}
[data-testid="stMetricValue"] {font-size: clamp(1.1rem, 2vw, 1.85rem);}
[data-testid="stMetricLabel"] {min-height: 1.4rem;}
[data-testid="stSidebarContent"] [data-testid="stRadio"] label {min-height: 2rem;}
h1 {font-size: clamp(1.65rem, 2.5vw, 2.4rem); letter-spacing: -.025em; padding-block: .35rem;}
h2 {font-size: clamp(1.35rem, 2vw, 1.8rem); padding-block: .3rem;}
</style>
"""


def export_table(frame, name):
    """Show compact results and offer the same rows in an Excel-friendly CSV."""
    st.dataframe(frame, hide_index=True, width="stretch")
    st.download_button("Download table (.csv)", frame.to_csv(index=False).encode("utf-8-sig"),
                       f"{name}.csv", "text/csv", key=name)


def period(rows, key, container=st):
    """Offer only years supported by the current view and population."""
    years = sorted({row["sale_year"] for row in rows})
    left, right = container.columns(2)
    start = left.selectbox("Start year", years, key=f"{key}_start")
    end_years = [year for year in years if year >= start]
    end = right.selectbox("End year", end_years, index=len(end_years) - 1, key=f"{key}_end")
    return start, end


def show_trend(rows, measures, *, grouped=False, endpoints=False):
    """Render a price chart when the active filters return values."""
    points = price_points(rows, measures, grouped=grouped)
    if points.empty:
        st.info("No price observations are available for these filters.")
        return
    st.plotly_chart(trend(points, endpoints=endpoints), width="stretch")


def context(period_label, population, price_basis, coverage):
    """Keep the analytical scope visible alongside the findings."""
    st.caption(f"{period_label}  ·  {POPULATIONS[population]}  ·  {price_basis}  ·  {coverage}")


def metrics(*cards):
    """Display a compact set of comparable metrics with plain-language labels."""
    for panel, (label, value, explanation) in zip(st.columns(len(cards), gap="small"), cards):
        panel.metric(label, value, help=explanation, border=True)


def national(rows, population):
    """Show national prices, sales, and movements for the selected period."""
    st.header("National overview")
    available = annual_rows(rows, population)
    start, end = period(available, f"national_{population}", st.sidebar)
    selected = annual_rows(rows, population, start, end)
    first, last = selected[0], selected[-1]
    context(f"{start}–{end}", population, "Nominal & March 2026 pounds", "Complete annual data")
    source_count = sum(row["transaction_count"] for row in rows if row["population"] == "ALL")
    real_change = growth(last["median_real_gbp"], first["median_real_gbp"]) if start != end else None
    nominal_change = growth(last["median_nominal_gbp"], first["median_nominal_gbp"]) if start != end else None
    selected_count = sum(row["transaction_count"] for row in selected)
    if real_change is not None:
        st.markdown(f"**Real median change {percentage(real_change)}** over the selected period, "
                    f"from {pounds(first['median_real_gbp'])} to {pounds(last['median_real_gbp'])}. "
                    f"Nominal median change {percentage(nominal_change)}.")
    else:
        st.markdown(f"**{last['transaction_count']:,} sales in {end}** at the selected reporting population.")
    metrics(
        (f"{end} real median", pounds(last["median_real_gbp"]), "Median sale price in March 2026 pounds."),
        (f"{end} nominal median", pounds(last["median_nominal_gbp"]), "Median of recorded sale prices."),
        ("Selected sales", f"{selected_count:,}", "Sales in the selected years and reporting population."),
        ("Source transactions", f"{source_count:,}", "All approved complete years and both categories."),
    )
    volume = pd.DataFrame({"Year": [row["sale_year"] for row in selected],
                           "Sales": [row["transaction_count"] for row in selected]})
    price_panel, volume_panel = st.columns([3, 2])
    with price_panel:
        st.subheader("Median sale price")
        show_trend(selected, ("nominal", "real"))
    with volume_panel:
        st.subheader("Transaction volume")
        figure = px.bar(volume, x="Year", y="Sales", color_discrete_sequence=["#087F83"])
        figure.update_traces(hovertemplate="%{x}<br>%{y:,d} sales<extra></extra>")
        figure.update_xaxes(tickformat="d")
        st.plotly_chart(style(figure, ",d"), width="stretch")
    yoy = pd.DataFrame([
        {"Year": row["sale_year"], "Series": PRICE_LABELS[measure], "Growth (%)": float(value)}
        for row in selected for measure in PRICE_LABELS
        if (value := row[f"{measure}_yoy_pct"]) is not None
    ])
    with st.expander("Year-on-year median growth"):
        st.caption("Each year is compared with the preceding calendar year, even if it falls outside this filter.")
        if yoy.empty:
            st.info("The first year has no preceding observation.")
        else:
            figure = px.bar(yoy, x="Year", y="Growth (%)", color="Series", barmode="group",
                            color_discrete_map=PRICE_COLOURS, custom_data=["Series"])
            figure.update_traces(hovertemplate="%{customdata[0]} · %{x}<br>%{y:+.2f}%<extra></extra>")
            figure.update_yaxes(ticksuffix="%")
            st.plotly_chart(style(figure, ",.1f"), width="stretch")
    with st.expander("Annual figures and download"):
        st.caption(f"{last['transaction_count']:,} selected sales in {end}.")
        export_table(pd.DataFrame(selected), "national")


def grouped_page(rows, population, level, national_rows):
    """Show trends, endpoint comparisons and volumes at the exported group grain."""
    available = annual_rows(rows, population)
    if not available:
        st.info("This reporting population has no observations on this page.")
        return
    start, end = period(available, f"{level}_{population}", st.sidebar)
    measure = st.sidebar.radio("Price basis", list(PRICE_LABELS), format_func=PRICE_LABELS.get,
                               index=1, key=f"{level}_basis")
    endpoint_only = level == "country" or population == "ALL"
    coverage = "Published endpoints only" if endpoint_only else "Complete annual data"
    context(f"{start}–{end}", population, PRICE_LABELS[measure], coverage)
    names = sorted({row["group_name"] or "Unknown geography" for row in available})
    group_key = f"{level}_groups"
    if group_key not in st.session_state:
        st.session_state[group_key] = [name for name in names if name != "Unknown geography"]
    with st.sidebar.expander("Compare groups", expanded=True):
        if level == "region":
            all_button, clear_button = st.columns(2)
            all_button.button("Select all", on_click=st.session_state.update, args=({group_key: names},))
            clear_button.button("Clear all", on_click=st.session_state.update, args=({group_key: []},))
        groups = st.multiselect(
            {"country": "Countries", "region": "Regions", "property_type": "Property types"}[level],
            names, key=group_key,
        )
    selected = [
        row for row in annual_rows(rows, population, start, end)
        if (row["group_name"] or "Unknown geography") in groups
    ]
    if not selected:
        st.info("Select at least one group with observations in this period.")
        return
    latest_rows = [row for row in selected if row["sale_year"] == end]
    comparison = compare(selected, start, end, measure) if start != end else pd.DataFrame()
    eligible = (comparison[comparison["Comparison status"] == "Eligible"].sort_values("Change (%)")
                if not comparison.empty else comparison)
    if not eligible.empty:
        highest, lowest = eligible.iloc[-1], eligible.iloc[0]
        finding = f"**{highest['Group']}** led eligible selections at **{percentage(highest['Change (%)'])}**."
        if len(eligible) > 1:
            finding += f" **{lowest['Group']}** had the lowest change at **{percentage(lowest['Change (%)'])}**."
        st.markdown(finding)
    elif start != end:
        st.info("No selected groups have enough evidence at both endpoints for ranking.")
    sales = sum(row["transaction_count"] for row in latest_rows)
    cards = [
        (f"{end} selected sales", f"{sales:,}" if latest_rows else "Unavailable",
         "Sales in the selected groups at the end year."),
        ("Groups selected", f"{len(groups):,}", "Number of active group filters."),
    ]
    if start != end:
        unranked = len(groups) - len(eligible)
        cards.append(("Eligible for ranking", f"{len(eligible):,} of {len(groups):,}",
                      f"Requires a known group and at least {LOW_VOLUME} sales at both endpoints."))
        if unranked:
            st.warning(f"{unranked} selected groups are unranked. Check endpoint counts and comparison status below.")
    metrics(*cards)
    prices, ranks = st.columns([3, 2]) if not eligible.empty else (st.container(), None)
    with prices:
        st.subheader("Median sale price")
        show_trend(selected, (measure,), grouped=True, endpoints=endpoint_only)
    if ranks is not None:
        with ranks:
            st.subheader("Median price change")
            figure = px.bar(eligible, x="Change (%)", y="Group", orientation="h",
                            custom_data=["Start sales", "End sales", "Change (£)"])
            figure.update_traces(
                marker_color=["#087F83" if change >= 0 else "#A34619" for change in eligible["Change (%)"]],
                hovertemplate="<b>%{y}</b><br>%{x:+.2f}% · £%{customdata[2]:+,.2f}"
                              "<br>Start: %{customdata[0]:,d} sales<br>End: %{customdata[1]:,d} sales<extra></extra>",
            )
            figure.update_xaxes(ticksuffix="%")
            figure.update_yaxes(title=None, automargin=True)
            st.plotly_chart(style(figure, height=max(280, len(eligible) * 21 + 65)), width="stretch")
    if level != "property_type":
        total = next(row["transaction_count"] for row in national_rows
                     if row["sale_year"] == end and row["population"] == population)
        unknown = sum(row["transaction_count"] for row in available
                      if row["sale_year"] == end and row["group_key"] is None)
        st.caption(f"{(total - unknown) / total:.2%} of all {end} sales in this population had assigned {level} "
                   f"geography. Select Unknown geography to inspect the {unknown:,} unassigned sales.")
    if latest_rows:
        latest = pd.DataFrame({
            "Group": row["group_name"] or "Unknown geography",
            "Sales": row["transaction_count"], "Nominal median (£)": float(row["median_nominal_gbp"]),
            "Real median (£)": float(row["median_real_gbp"]),
        } for row in latest_rows)
        with st.expander(f"Sales and prices in {end}"):
            figure = px.bar(latest.sort_values("Sales"), y="Group", x="Sales", orientation="h",
                            color_discrete_sequence=PALETTE, custom_data=["Nominal median (£)", "Real median (£)"])
            figure.update_traces(hovertemplate="<b>%{y}</b><br>%{x:,d} sales<br>Nominal median £%{customdata[0]:,.2f}"
                                               "<br>Real median £%{customdata[1]:,.2f}<extra></extra>")
            figure.update_xaxes(tickformat=",d")
            figure.update_yaxes(title=None, automargin=True)
            st.plotly_chart(style(figure), width="stretch")
    if not comparison.empty:
        with st.expander("Endpoint comparison and download", expanded=len(eligible) < len(groups)):
            st.caption(f"Ranking requires {LOW_VOLUME} sales at each endpoint and a known group.")
            comparison = comparison.assign(Population=population, Start_year=start, End_year=end, Price_basis=measure)
            export_table(comparison, f"{level}-comparison")
    with st.expander("Available years and download"):
        export_table(pd.DataFrame(selected), f"{level}-annual")


def show_mortgage_income(latest, projection, target_year):
    """Estimate gross household income using a deposit and a loan-to-income multiple."""
    st.subheader("Estimated income to buy this home")
    deposit_control, multiple_control = st.columns(2)
    deposit_percent = deposit_control.number_input(
        "Deposit (% of price)", min_value=5, max_value=100, value=10, step=1,
    )
    multiple = multiple_control.number_input(
        "Mortgage multiple of annual income", min_value=1.0, max_value=8.0,
        value=4.5, step=0.1, format="%.1f",
    )
    scenarios = [(f"At the {latest['sale_date'].year} recorded sale price", latest["price_gbp"])]
    if projection is not None:
        scenarios.append((f"At the projected {target_year} price", projection["price"]))

    for panel, (label, price) in zip(st.columns(len(scenarios)), scenarios):
        mortgage = price * (100 - deposit_percent) / 100
        income = ceil(mortgage / multiple)
        panel.metric(label, f"£{income:,} a year", help="Estimated gross household income before tax.")
        panel.caption(f"£{price - mortgage:,.0f} deposit · £{mortgage:,.0f} mortgage")
    st.caption(
        "Illustrative gross household income before tax. Actual borrowing depends on the lender’s checks "
        "and your outgoings. Buying costs and monthly repayments are outside this calculation. "
        "[MoneyHelper mortgage affordability guide]"
        "(https://www.moneyhelper.org.uk/en/homes/buying-a-home/how-much-can-you-afford-to-borrow-for-a-mortgage)"
    )


def home_sales(signature, population):
    """Show recorded sales for a selected address and context from its postcode."""
    search = st.sidebar.text_input("Full postcode", placeholder="LS1 1AA", max_chars=12)
    key = property_sales.full_postcode(search)
    if not key:
        st.info("Enter a full postcode to find houses with recorded sales.")
        return

    rows = property_sales.sales(key, population)
    addresses = sorted({(row["house"], row["unit"], row["street"]) for row in rows if row["house"]})
    if not addresses:
        st.info("No addresses with recorded sales match this postcode and reporting population.")
        return

    address = st.sidebar.selectbox(
        "House number or name", addresses, index=None, key=f"home_address_{key}_{population}",
        format_func=lambda value: ", ".join(part for part in (value[1], value[0], value[2]) if part),
    )
    if address is None:
        st.info("Select a house number or name to view its sales.")
        return

    postcode_label = f"{key[:-3]} {key[-3:]}"
    history = [row for row in rows if (row["house"], row["unit"], row["street"]) == address]
    latest = history[0]
    st.subheader(", ".join(part for part in (address[1], address[0], address[2], postcode_label) if part))
    st.metric("Last recorded sale", pounds(latest["price_gbp"]))
    st.caption(f"Sold {latest['sale_date']:%d %B %Y} · {POPULATIONS[population]} · nominal prices")

    # Anchor the five quarters to the fixed end of the approved complete-year release.
    quarters = pd.period_range(end=f"{postcode.LAST_YEAR}Q4", periods=5, freq="Q")
    local = pd.DataFrame(rows)
    local["quarter"] = pd.to_datetime(local["sale_date"]).dt.to_period("Q")
    summary = (local.groupby("quarter")["price_gbp"].agg(median="median", sales="size")
               .reindex(quarters))
    summary["sales"] = summary["sales"].fillna(0).astype(int)
    summary["period"] = quarters.strftime("Q%q %Y")
    summary["highlight"] = ["Earlier quarters"] * (len(quarters) - 1) + ["Latest release quarter"]
    summary["price_label"] = summary["median"].map(lambda price: pounds(price) if pd.notna(price) else "")

    st.subheader("Median sale price in this postcode")
    st.caption("Five quarters through the end of the release. Empty quarters had no recorded sales.")
    if summary["median"].notna().any():
        chart = px.bar(
            summary, x="period", y="median", color="highlight", text="price_label",
            hover_data={"sales": True, "highlight": False, "price_label": False},
            labels={"period": "Quarter", "median": "Median sale price", "sales": "Recorded sales"},
            color_discrete_map={"Earlier quarters": "#adb4c6", "Latest release quarter": "#ef747f"},
            category_orders={"period": summary["period"].tolist()},
        )
        chart.update_traces(textposition="outside", cliponaxis=False)
        chart.update_layout(showlegend=False, xaxis_title=None, yaxis_tickprefix="£")
        st.plotly_chart(chart, width="stretch")
    latest_quarter, prior_quarter = summary.iloc[-1], summary.iloc[-2]
    change = latest_quarter["median"] - prior_quarter["median"]
    change_label = "Unavailable"
    if pd.notna(change):
        sign = "+" if change > 0 else "−" if change < 0 else ""
        change_label = f"{sign}{pounds(abs(change))}"
    metrics(
        (f"Postcode sales · {latest_quarter['period']}", f"{latest_quarter['sales']:,}",
         "Recorded sales in the selected full postcode and reporting population."),
        ("Postcode median change", change_label,
         "Change from the previous quarter. Both quarters need recorded sales."),
    )
    st.subheader("Future price estimate")
    target_year = st.selectbox(
        "Projection year", range(postcode.LAST_YEAR + 1, postcode.LAST_YEAR + 6), index=4,
        key="home_projection_year",
    )
    projection = None
    try:
        projection = property_sales.project_price(signature, key, population, latest, target_year)
    except DashboardDataError:
        st.info("The estimate needs the annual postcode price summaries, which are currently unavailable.")
    else:
        if projection is None:
            st.info("The estimate needs a sale for this home within the last ten release years and "
                    "at least five years of local price data with 30 sales per year, including a recent year.")
        else:
            start, end = projection["years"]
            st.markdown(f"**Your home could be worth about £{projection['price']:,.0f} in {target_year}.**")
            st.caption(
                f"Regression estimate in nominal pounds · {projection['annual_rate']:+.1%} per year "
                f"from {projection['geography']} medians ({start}–{end}). "
                f"Applied to the home's {latest['sale_date'].year} recorded sale price. "
                "The estimate assumes the local trend continues."
            )
    with st.expander("What would improve this estimate?"):
        st.write("Recent sales of comparable homes and property-level data on floor area, bedrooms, "
                 "condition, renovations, and remaining lease length would support a more tailored model.")
    show_mortgage_income(latest, projection, target_year)
    with st.expander("Home sale history"):
        st.dataframe(
            pd.DataFrame([{"Sale date": row["sale_date"], "Price paid": pounds(row["price_gbp"])}
                          for row in history]),
            hide_index=True, width="stretch",
        )


def postcodes(signature, legacy_rows, population):
    """Explore annual aggregates for one observed area, district or sector."""
    st.header("Postcode exploration")
    view = st.sidebar.radio("Postcode view", ("Area, district or sector", "Find a home"))
    if view == "Find a home":
        home_sales(signature, population)
        return
    search = st.sidebar.text_input("Find postcode", placeholder="LS, LS1 or LS1 1",
                                   help="Use an area, district or sector. Case and whitespace are flexible.")
    match = {}
    if search.strip():
        matches = postcode.find(signature, search)
        if not matches:
            st.warning("No observed area, district or sector matches that identifier.")
        else:
            match_labels = {
                f"{row[row['level']]} ({row['level']})": row for row in matches
            }
            canonical = " ".join(search.upper().split())
            labels = sorted(match_labels, key=lambda label: match_labels[label][match_labels[label]["level"]] != canonical)
            label = (st.sidebar.selectbox("Matching identifiers", labels, key=f"postcode_match_{canonical}")
                     if len(match_labels) > 1 else next(iter(match_labels)))
            match = match_labels[label]
    areas = [row["area"] for row in postcode.options(signature, "area")]
    default_area = match.get("area", next((value for value in areas if value), ""))
    area = st.sidebar.selectbox("Postcode area", areas, index=areas.index(default_area),
                                format_func=lambda value: value or "Unknown postcode", key=f"area_{default_area}")
    districts = ["", *(row["district"] for row in postcode.options(signature, "district", area))] if area else [""]
    default_district = match.get("district", "") if match.get("area") == area else ""
    district = st.sidebar.selectbox("Postcode district", districts, index=districts.index(default_district),
                                    format_func=lambda value: value or "All districts • area total",
                                    disabled=not area, key=f"district_{area}_{default_district}")
    sectors = ["", *(row["sector"] for row in postcode.options(signature, "sector", area, district))] if district else [""]
    default_sector = match.get("sector", "") if match.get("district") == district else ""
    sector = st.sidebar.selectbox("Postcode sector", sectors, index=sectors.index(default_sector),
                                  format_func=lambda value: value or "All sectors • district total",
                                  disabled=not district, key=f"sector_{district}_{default_sector}")
    level = "sector" if sector else "district" if district else "area"
    key = sector or district or area
    years = [{"sale_year": year} for year in range(postcode.FIRST_YEAR, postcode.LAST_YEAR + 1)]
    start, end = period(years, "postcode_period", st.sidebar)
    basis = st.sidebar.radio("Price basis", list(PRICE_LABELS), format_func=PRICE_LABELS.get, index=1,
                             key="postcode_basis")
    context(f"{start}–{end}", population, PRICE_LABELS[basis], f"Annual • {key or 'Unknown postcode'}")
    all_rows = postcode.annual(signature, level, area, district, sector, population)
    rows, missing = postcode.observations(all_rows, start, end)
    if missing:
        st.info("No sales observed for this selection in " + ", ".join(map(str, missing)) + ".")
    if not rows:
        st.info("There are no observations for this period and population.")
        return
    endpoints = {row["sale_year"]: row for row in rows}
    first, last = endpoints.get(start, {}), endpoints.get(end, {})
    counts = (first.get("transaction_count"), last.get("transaction_count"))
    med = f"median_{basis}_gbp"
    change = growth(last.get(med), first.get(med)) if start != end else None
    metrics(
        ("Sales in period", f"{sum(row['transaction_count'] for row in rows):,}", "Observed sales in selected years."),
        (f"{end} median", pounds(last.get(med)), "Observed median for the selected price basis."),
        ("Median change", percentage(change), "Comparison of the selected start and end years."),
    )
    thin = [str(row["sale_year"]) for row in rows if row["transaction_count"] < LOW_VOLUME]
    if thin:
        st.warning(f"Fewer than {LOW_VOLUME} sales in {', '.join(thin)}. Small samples can move the median sharply.")
    if start != end and (not key or any(count is None or count < LOW_VOLUME for count in counts)):
        st.caption(f"This comparison is unranked. Ranking requires a known postcode and {LOW_VOLUME} sales at both endpoints.")
    points = price_points(rows, (basis,))
    if missing:
        gaps = pd.DataFrame({"Year": missing, "Series": PRICE_LABELS[basis]})
        points = pd.concat([points, gaps], ignore_index=True).sort_values("Year")
    prices, sales = st.columns([3, 2])
    with prices:
        st.subheader("Annual median sale price")
        st.plotly_chart(trend(points), width="stretch")
    with sales:
        st.subheader("Annual sales")
        figure = px.bar(pd.DataFrame(rows), x="sale_year", y="transaction_count",
                        labels={"sale_year": "Year", "transaction_count": "Sales"}, color_discrete_sequence=PALETTE)
        figure.update_xaxes(tickformat="d")
        figure.update_traces(hovertemplate="%{x}<br>%{y:,d} sales<extra></extra>")
        st.plotly_chart(style(figure, ",d"), width="stretch")
    with st.expander("Annual means, medians, year-on-year growth and download", expanded=True):
        export_table(pd.DataFrame(rows).assign(level=level, area=area, district=district, sector=sector),
                     "postcode-annual")
    with st.expander("Published postcode benchmarks"):
        for summary in legacy_rows:
            if summary["row_kind"] == "summary" and summary["reporting_level"] == level:
                st.write(f"{summary['start_year']}–2025, Category A: {summary['declining_keys']:,} of "
                         f"{summary['eligible_keys']:,} eligible groups recorded a real median decline.")
                detail = next((row for row in legacy_rows if row["row_kind"] == "group"
                               and row["reporting_level"] == level and row["start_year"] == summary["start_year"]
                               and row["group_key"] == (key or None)), None)
                if detail:
                    export_table(pd.DataFrame([{**detail, "population": "A", "end_year": 2025}]),
                                 f"postcode-benchmark-{summary['start_year']}")


def methodology(live, evidence, release):
    """Explain audited coverage, release selection and how to interpret medians."""
    st.header("Data quality and methodology")
    _, sales, matched_cpih, _, reference, category_b, missing, unmatched, unresolved = (
        evidence["audit"]["coverage"]["rows"][0]
    )
    years = sorted({row["sale_year"] for row in live["national"]})
    context(f"{min(years)}–{max(years)}", "ALL", "March 2026 inflation reference", "Complete annual data")
    metrics(
        ("Postcode match rate", f"{(sales-unresolved)/sales:.6%}", "Sales with a matching postcode directory record."),
        ("Monthly CPIH match rate", f"{matched_cpih/sales:.2%}", "Sales with a matching sale-month CPIH index."),
        ("Approved source sales", f"{sales:,}", "Both categories across the approved complete years."),
    )
    st.write(f"**{missing:,}** sales had no postcode and **{unmatched:,}** did not match the postcode directory. "
             "They remain in national results. Geography reflects the directory release and may differ "
             "from boundaries or postcode usage at the time of sale.")
    files = live["snapshots"]
    st.write(f"Reporting cutoff **{max(years)}**, with complete years from **{min(years)}** and "
             f"**{len(files)}** checksum-selected Land Registry Price Paid Data files or split-file parts.")
    st.write(f"The combined view includes **{category_b:,}** Category B transactions. Category A is the "
             "provisional starting view for standard transactions. The source counts include "
             f"**{evidence['profile']['payloads']['cross_file_distinct_keys']:,}** groups with identical "
             "non-ID fields across files. These were retained because the matching fields alone do not establish duplication.")
    ref = live["reference"]
    st.markdown("**Interpretation:** The medians describe properties that sold. Changes in the mix of sales "
                "can move a median even when like-for-like prices stay steady.")
    with st.expander("Inflation, geography and sample size", expanded=True):
        st.write(f"Real prices use sale price × **{reference}** ÷ the ONS L522 CPIH index for its sale month. "
                 "The median is calculated after adjustment. Nominal prices are the amounts paid.")
        st.write(f"ONS Postcode Directory release **{ref[2]}** · ONS L522 release **{ref[5]}**.")
        st.caption("Contains HM Land Registry data © Crown copyright and database right 2021. "
                   "This data is licensed under the Open Government Licence v3.0.")
        st.write(f"Ranking requires **{LOW_VOLUME} sales at each endpoint**. Counts remain visible for small groups.")
    with st.expander("Release verification and timestamps"):
        st.write(f"The analytical release was registered **{release['published_at']}**. "
                 "The application verifies the selected snapshots and national cache when you change a filter.")
        st.dataframe(pd.DataFrame([
            {"Analytical output": name, "File timestamp (UTC)": date}
            for name, date in release["computed_at"].items() if name in
            ("national", "region", "country_type", "postcode", "quality", "audit")
        ]), hide_index=True, width="stretch")
    with st.expander("Annual quality figures and download"):
        export_table(pd.DataFrame(evidence["quality"]["rows"]), "quality-by-year-category")


def main():
    """Render the selected page using the verified analytical release."""
    st.set_page_config(page_title=TITLE, layout="wide", initial_sidebar_state="expanded")
    st.markdown(LAYOUT, unsafe_allow_html=True)
    st.title(TITLE)
    st.sidebar.header("Explore the market")
    page = st.sidebar.radio("Analysis page", PAGES, label_visibility="collapsed",
                            format_func=lambda value: "Data quality & methods" if value == PAGES[-1] else value)
    population = "A"
    if page in PAGES[:4]:
        st.sidebar.divider()
        st.sidebar.subheader("Filters")
        population = st.sidebar.radio("Reporting population", list(POPULATIONS), format_func=POPULATIONS.get)
    try:
        with st.spinner("Verifying the analytical release…"):
            live, release, evidence = load_release()
    except DashboardDataError as error:
        LOG.warning("Dashboard release unavailable")
        st.error(str(error))
        return
    national_rows = live["national"]
    if page == PAGES[0]:
        national(national_rows, population)
    elif page == PAGES[1]:
        st.header(page)
        level = st.sidebar.radio("Geography", ("region", "country"), format_func=str.title, horizontal=True)
        rows = evidence["region"]["rows"] if level == "region" else [
            row for row in evidence["country_type"]["rows"] if row["reporting_level"] == "country"
        ]
        grouped_page(rows, population, level, national_rows)
    elif page == PAGES[2]:
        st.header(page)
        rows = [row for row in evidence["country_type"]["rows"] if row["reporting_level"] == "property_type"]
        grouped_page(rows, population, "property_type", national_rows)
    elif page == PAGES[3]:
        try:
            postcodes(live_signature(live), evidence["postcode"]["rows"], population)
        except DashboardDataError as error:
            st.error(str(error))
    elif page == "Housing market map":
        market_map.show(evidence["region"]["rows"], live_signature(live))
    else:
        methodology(live, evidence, release)


if __name__ == "__main__":
    main()
