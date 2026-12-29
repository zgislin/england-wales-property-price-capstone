"""Display the approved property-price release as a Streamlit application.

Streamlit reruns this file when a visitor changes a control. main() therefore
verifies the release before passing its small result sets to the page functions.
The page functions choose rows and present results; the loaders and analytical
SQL are responsible for preparing and validating the underlying data.

Read this file from main() into the selected page, then follow its helpers.
Widget keys keep unrelated filters separate when visitors move between pages.
"""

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
from src import rankings_view
from src import buyer_tools_view, home_insights_view, housing_context_view
from src import home_search_view

TITLE = "England & Wales Property Market Intelligence"
PAGES = ("National overview", "Regions and countries", "Property types",
         "Postcode exploration", "Budget explorer", "Local housing context",
         "Housing market map", "Top 10 rankings", "Data quality and methodology")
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
    """Download exactly the displayed rows so the export matches the active view.

    UTF-8 with a byte-order mark helps spreadsheet programs recognise pound
    symbols and other non-ASCII characters when opening the CSV directly.
    """
    st.dataframe(frame, hide_index=True, width="stretch")
    st.download_button("Download table (.csv)", frame.to_csv(index=False).encode("utf-8-sig"),
                       f"{name}.csv", "text/csv", key=name)


def period(rows, key, container=st):
    """Offer observed years and prevent an end year earlier than the start.

    Each page supplies its own key so Streamlit does not reuse another page's
    filter state. Options come from the supplied rows, not an assumed calendar.
    """
    years = sorted({row["sale_year"] for row in rows})
    left, right = container.columns(2)
    start = left.selectbox("Start year", years, key=f"{key}_start")
    end_years = [year for year in years if year >= start]
    end = right.selectbox("End year", end_years, index=len(end_years) - 1, key=f"{key}_end")
    return start, end


def show_trend(rows, measures, *, grouped=False, endpoints=False):
    """Handle an empty selection explicitly instead of drawing a misleading chart."""
    points = price_points(rows, measures, grouped=grouped)
    if points.empty:
        st.info("No price observations are available for these filters.")
        return
    st.plotly_chart(trend(points, endpoints=endpoints), width="stretch")


def context(period_label, population, price_basis, coverage):
    """Keep period, population and price basis beside results to prevent mixed comparisons."""
    st.caption(f"{period_label}  ·  {POPULATIONS[population]}  ·  {price_basis}  ·  {coverage}")


def metrics(*cards):
    """Render each (label, value, explanation) card with its own supporting help text."""
    for panel, (label, value, explanation) in zip(st.columns(len(cards), gap="small"), cards):
        panel.metric(label, value, help=explanation, border=True)


def national_comparison(rows, population, year, title, colour):
    """Use each group's published median for the exact requested year and population.

    The compact exports do not cover every population/year combination. Show a
    coverage message rather than borrowing a different year's values. Unknown
    or small groups stay out of these headline comparisons.
    """
    st.subheader(title)
    st.caption(f"{year} · {POPULATIONS[population]} · Real median in March 2026 pounds")
    published = [row for row in rows if row["population"] == population]
    matching = [row for row in published if row["sale_year"] == year]
    if not matching:
        years = ", ".join(str(value) for value in sorted({row["sale_year"] for row in published}))
        st.info(f"No published comparison is available for {year} and {POPULATIONS[population]}. "
                f"Published years: {years or 'none'}.")
        return
    eligible = [
        row for row in matching
        if row["group_key"] is not None and row["group_name"]
        and row["median_real_gbp"] is not None and row["transaction_count"] >= LOW_VOLUME
    ]
    if not eligible:
        st.info(f"No known groups have at least {LOW_VOLUME} sales for this comparison.")
        return
    frame = pd.DataFrame({
        "Group": row["group_name"], "Real median (£)": float(row["median_real_gbp"]),
        "Sales": row["transaction_count"],
    } for row in eligible).sort_values("Real median (£)")
    figure = px.bar(frame, x="Real median (£)", y="Group", orientation="h",
                    color_discrete_sequence=[colour], custom_data=["Sales"])
    figure.update_traces(
        hovertemplate=f"<b>%{{y}}</b> · {year}<br>Real median £%{{x:,.2f}}"
                      "<br>%{customdata[0]:,d} sales<extra></extra>",
    )
    figure.update_xaxes(title=None, tickprefix="£", tickformat=",.0f")
    figure.update_yaxes(title=None, automargin=True)
    st.plotly_chart(style(figure, height=340), width="stretch")
    omitted = len(matching) - len(eligible)
    if omitted:
        st.caption(f"{omitted} unknown or low-volume groups are omitted. "
                   f"Comparisons require at least {LOW_VOLUME} sales per group.")


def national(rows, population, evidence):
    """Build the landing overview from national rows and verified comparison exports.

    Growth uses the visitor's endpoint medians. CPIH coverage comes from the
    full-release audit, so its caption explicitly states that different scope.
    A regional or property-type median is used as published, never averaged to
    replace the national median.
    """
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
    # The audit has one complete-release row: total sales, then CPIH matches.
    _, audited_sales, matched_cpih, *_ = evidence["audit"]["coverage"]["rows"][0]
    full_years = sorted({row["sale_year"] for row in rows})
    full_period = f"{full_years[0]}–{full_years[-1]}"
    metrics(
        ("Real price growth", percentage(real_change),
         f"Change in the national real median from {pounds(first['median_real_gbp'])} in {start} "
         f"to {pounds(last['median_real_gbp'])} in {end}, for {POPULATIONS[population]}. "
         "Select two different years to compare growth."),
        ("CPIH coverage", f"{matched_cpih/audited_sales:.2%}",
         f"Share of all {audited_sales:,} sales in the full {full_period} release with a matching "
         "sale-month CPIH index. Covers Categories A and B and does not change with the filters."),
    )
    st.caption(f"CPIH coverage: full {full_period} release, Categories A and B "
               f"({matched_cpih:,} of {audited_sales:,} sales).")
    st.subheader("Historical property price trends")
    points = price_points(selected, ("nominal", "real"))
    if points.empty:
        st.info("No price observations are available for these filters.")
    else:
        figure = trend(points)
        figure.update_layout(height=350)
        st.plotly_chart(figure, width="stretch")
    if nominal_change is not None:
        st.caption(f"{start}–{end} nominal median change: {percentage(nominal_change)}. "
                   "Real prices adjust each sale for inflation before calculating the median.")

    region_panel, property_panel = st.columns(2, gap="large")
    with region_panel:
        national_comparison(evidence["region"]["rows"], population, end, "Regional comparison", "#087F83")
    with property_panel:
        property_rows = [row for row in evidence["country_type"]["rows"]
                         if row["reporting_level"] == "property_type"]
        national_comparison(property_rows, population, end, "Property types", "#233B63")

    st.subheader("Sales and prices")
    metrics(
        (f"{end} real median", pounds(last["median_real_gbp"]), "Median sale price in March 2026 pounds."),
        (f"{end} nominal median", pounds(last["median_nominal_gbp"]), "Median of recorded sale prices."),
        ("Selected sales", f"{selected_count:,}", "Sales in the selected years and reporting population."),
        ("Source transactions", f"{source_count:,}", "All approved complete years and both categories."),
    )
    volume = pd.DataFrame({"Year": [row["sale_year"] for row in selected],
                           "Sales": [row["transaction_count"] for row in selected]})
    with st.expander("Transaction volume"):
        figure = px.bar(volume, x="Year", y="Sales", color_discrete_sequence=["#087F83"])
        figure.update_traces(hovertemplate="%{x}<br>%{y:,d} sales<extra></extra>")
        figure.update_xaxes(tickformat="d")
        st.plotly_chart(style(figure, ",d"), width="stretch")
    growth_rows = []
    for row in selected:
        for measure, label in PRICE_LABELS.items():
            yearly_change = row[f"{measure}_yoy_pct"]
            if yearly_change is not None:
                growth_rows.append({
                    "Year": row["sale_year"], "Series": label, "Growth (%)": float(yearly_change),
                })
    yoy = pd.DataFrame(growth_rows)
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
    """Compare selected countries, regions or types without changing their data grain.

    Some exports contain only endpoint years for the combined population. Those
    charts use separate markers. Missing endpoints and low counts remain visible
    in comparison tables so an unranked result does not disappear silently.
    """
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
    """Illustrate income = (price minus deposit) / loan-to-income multiple.

    Round required income upwards to whole pounds. A projection is displayed as
    a separate scenario; the recorded sale remains visible as an observed value.
    The accompanying text explains what this simplified calculation leaves out.
    """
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


def change_home_page(page_key, cursors_key, direction, next_cursor=None):
    """Remember page-boundary addresses so previous/next navigation stays stable.

    A cursor is the last full home identity on a page. It lets the database start
    after that home instead of counting and skipping all earlier transactions.
    """
    current_page = st.session_state[page_key]
    if direction > 0:
        saved_cursors = st.session_state[cursors_key][:current_page + 1]
        st.session_state[cursors_key] = saved_cursors + [next_cursor]
    st.session_state[page_key] = max(0, current_page + direction)


def format_address(address):
    """Include the unit as well as the house so separate flats keep distinct labels."""
    house, unit, street = address
    return ", ".join(part for part in (unit, house, street) if part)


def format_home(home):
    """Show the full postcode because a prefix can contain identical street/house names."""
    postcode_key, house, unit, street = home
    postcode_label = f"{postcode_key[:-3]} {postcode_key[-3:]}"
    return ", ".join(part for part in (unit, house, street, postcode_label) if part)


def select_home(signature, population):
    """Return the chosen full postcode, its sale rows and one address identity.

    A full-code search uses the existing small postcode query. A partial search
    requests only one address page, then loads sales for the chosen full code.
    Keeping those steps separate prevents a prefix from becoming a mixed
    postcode series in the home's history, quarter chart or projection.
    """
    search = st.sidebar.text_input(
        "Full or partial postcode", placeholder="LS1 or LS1 1AA", max_chars=12,
        help="Use a full postcode or a prefix containing a number. LS1 includes LS10–LS19; LS is too broad.",
    )
    query = property_sales.search_postcode(search)
    if not query:
        st.info("Enter a full postcode or a partial postcode containing a number, such as LS1. "
                "An area alone, such as LS, is too broad.")
        return None

    key = property_sales.full_postcode(query)
    if key:
        rows = property_sales.sales(key, population)
        # One home can have several sales. Deduplicate its address, not its history.
        unique_addresses = set()
        for row in rows:
            if row["house"]:
                unique_addresses.add((row["house"], row["unit"], row["street"]))
        addresses = sorted(unique_addresses)
        if not addresses:
            st.info("No addresses with recorded sales match this postcode and reporting population.")
            return None
        selector_key = f"home_address_{key}_{population}"
        home_search_view.home_list(
            [{"postcode": key, "house": house, "unit": unit, "street": street}
             for house, unit, street in addresses],
            f"home_rows_{key}_{population}_{signature}", selector_key, include_postcode=False,
        )
        address = st.sidebar.selectbox(
            "House number or name", addresses, index=None, key=selector_key,
            format_func=format_address,
        )
        if address is None:
            st.info("Click a home in the list to explore its prices, or select it in the sidebar.")
            return None
        return key, rows, address

    # Including the release and population stops an old search page being reused
    # after the visitor changes cohorts or the underlying release is refreshed.
    context_key = f"home_prefix_{query}_{population}_{signature}"
    page_key, cursors_key = f"{context_key}_page", f"{context_key}_cursors"
    if page_key not in st.session_state:
        st.session_state[page_key] = 0
        st.session_state[cursors_key] = [None]
    page = st.session_state[page_key]
    page_size = 50
    results = property_sales.search_homes(
        query, population, after=st.session_state[cursors_key][page],
        limit=page_size, exact_district=False,
    )
    # The extra result is only a look-ahead signal, not a home to skip on Next.
    homes = results[:page_size]
    has_more = len(results) > page_size
    if not homes:
        st.info("No homes with recorded sales match this postcode prefix and reporting population.")
        return None

    st.subheader(f"Homes with postcodes starting {query}")
    st.caption(f"Page {page + 1} · {len(homes)} homes shown · {POPULATIONS[population]}")
    identities = []
    for home in homes:
        postcode_key = home["postcode"]
        identities.append((postcode_key, home["house"], home["unit"], home["street"]))
    home_search_view.home_list(homes, f"{context_key}_rows_{page}", f"{context_key}_choice_{page}")
    previous, following = st.columns(2)
    previous.button(
        "Previous homes", disabled=page == 0, key=f"{context_key}_previous",
        on_click=change_home_page, args=(page_key, cursors_key, -1),
    )
    following.button(
        "Next homes", disabled=not has_more, key=f"{context_key}_next",
        on_click=change_home_page, args=(page_key, cursors_key, 1, identities[-1]),
    )
    selected = st.sidebar.selectbox(
        "Choose home", identities, index=None, key=f"{context_key}_choice_{page}",
        format_func=format_home,
    )
    if selected is None:
        st.info("Choose a home from this page to view its recorded sales.")
        return None
    key, *address = selected
    return key, property_sales.sales(key, population), tuple(address)


def home_sales(signature, population):
    """Keep one home's sales separate from its full postcode's market context.

    The history table filters to a complete address including the unit. The
    quarterly chart intentionally describes all recorded sales in that postcode,
    which provides context without pretending they are repeat sales of this home.
    """
    selection = select_home(signature, population)
    if selection is None:
        return
    key, rows, address = selection

    history = [row for row in rows if (row["house"], row["unit"], row["street"]) == address]
    if not history:
        st.info("No recorded sales are available for the selected home.")
        return
    latest = history[0]
    home_search_view.home_summary(key, address, history, rows, population)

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
        sign = ""
        if change > 0:
            sign = "+"
        elif change < 0:
            sign = "−"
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
    details = home_insights_view.show_home_insights(signature, population, key, address)
    buyer_tools_view.show_comparables(signature, population, key, address)
    home_insights_view.show_repayments(latest["price_gbp"])
    if details is not None:
        housing_context_view.show_home_context(signature, details.get("local_authority_code"))


def postcodes(signature, legacy_rows, population):
    """Drill down through postcode parents and show observed annual aggregates.

    Area, district and sector totals were calculated at their own grains. A
    missing year gets a chart gap instead of an invented value; benchmark rows
    remain labelled separately because they cover fixed comparison periods.
    """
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
            match_labels = {}
            for row in matches:
                identifier = row[row["level"]]
                label = f"{identifier} ({row['level']})"
                match_labels[label] = row
            canonical = " ".join(search.upper().split())

            def match_priority(label):
                """Prefer the visitor's exact spelling when compact identifiers are ambiguous."""
                candidate = match_labels[label]
                return candidate[candidate["level"]] != canonical

            labels = sorted(match_labels, key=match_priority)
            if len(match_labels) > 1:
                label = st.sidebar.selectbox("Matching identifiers", labels, key=f"postcode_match_{canonical}")
            else:
                label = next(iter(match_labels))
            match = match_labels[label]
    areas = [row["area"] for row in postcode.options(signature, "area")]
    first_named_area = ""
    for available_area in areas:
        if available_area:
            first_named_area = available_area
            break
    default_area = match.get("area", first_named_area)
    area = st.sidebar.selectbox("Postcode area", areas, index=areas.index(default_area),
                                format_func=lambda value: value or "Unknown postcode", key=f"area_{default_area}")

    # Reset child choices when their parent changes. The blank option requests
    # the parent's own aggregate rather than averaging the child medians.
    districts = [""]
    if area:
        districts.extend(row["district"] for row in postcode.options(signature, "district", area))
    default_district = ""
    if match.get("area") == area:
        default_district = match.get("district", "")
    district = st.sidebar.selectbox("Postcode district", districts, index=districts.index(default_district),
                                    format_func=lambda value: value or "All districts • area total",
                                    disabled=not area, key=f"district_{area}_{default_district}")
    sectors = [""]
    if district:
        sectors.extend(row["sector"] for row in postcode.options(signature, "sector", area, district))
    default_sector = ""
    if match.get("district") == district:
        default_sector = match.get("sector", "")
    sector = st.sidebar.selectbox("Postcode sector", sectors, index=sectors.index(default_sector),
                                  format_func=lambda value: value or "All sectors • district total",
                                  disabled=not district, key=f"sector_{district}_{default_sector}")
    level = "area"
    if sector:
        level = "sector"
    elif district:
        level = "district"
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
    median_column = f"median_{basis}_gbp"
    change = growth(last.get(median_column), first.get(median_column)) if start != end else None
    metrics(
        ("Sales in period", f"{sum(row['transaction_count'] for row in rows):,}", "Observed sales in selected years."),
        (f"{end} median", pounds(last.get(median_column)), "Observed median for the selected price basis."),
        ("Median change", percentage(change), "Comparison of the selected start and end years."),
    )
    low_volume_years = [str(row["sale_year"]) for row in rows if row["transaction_count"] < LOW_VOLUME]
    if low_volume_years:
        st.warning(f"Fewer than {LOW_VOLUME} sales in {', '.join(low_volume_years)}. Small samples can move the median sharply.")
    if start != end and (not key or any(count is None or count < LOW_VOLUME for count in counts)):
        st.caption(f"This comparison is unranked. Ranking requires a known postcode and {LOW_VOLUME} sales at both endpoints.")
    points = price_points(rows, (basis,))
    if missing:
        # NaN-valued placeholder rows make Plotly break the line at missing years.
        # They are display gaps, not fabricated observations in the export.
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
                detail = None
                for benchmark in legacy_rows:
                    if (benchmark["row_kind"] == "group" and benchmark["reporting_level"] == level
                            and benchmark["start_year"] == summary["start_year"]
                            and benchmark["group_key"] == (key or None)):
                        detail = benchmark
                        break
                if detail:
                    export_table(pd.DataFrame([{**detail, "population": "A", "end_year": 2025}]),
                                 f"postcode-benchmark-{summary['start_year']}")


def methodology(live, evidence, release):
    """Expose the evidence and limitations behind the numbers on the other pages.

    Coverage counts use the full audited population, while source metadata and
    file timestamps explain which release is being shown. This helps a visitor
    distinguish data quality, statistical interpretation and refresh timing.
    """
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
    # Release metadata follows the geography and CPIH columns in read_live().
    reference_metadata = live["reference"]
    st.markdown("**Interpretation:** The medians describe properties that sold. Changes in the mix of sales "
                "can move a median even when like-for-like prices stay steady.")
    with st.expander("Inflation, geography and sample size", expanded=True):
        st.write(f"Real prices use sale price × **{reference}** ÷ the ONS L522 CPIH index for its sale month. "
                 "The median is calculated after adjustment. Nominal prices are the amounts paid.")
        st.write(f"ONS Postcode Directory release **{reference_metadata[2]}** · ONS L522 release **{reference_metadata[5]}**.")
        st.caption("Contains HM Land Registry data © Crown copyright and database right 2021. "
                   "This data is licensed under the Open Government Licence v3.0.")
        st.write(f"Regional, country and property-type change rankings require **{LOW_VOLUME} sales at each endpoint**. "
                 "The Top 10 address rankings use their own recorded-sale rules.")
    with st.expander("Release verification and timestamps"):
        st.write(f"The analytical release was registered **{release['published_at']}**. "
                 "The application verifies the selected snapshots and national cache when you change a filter.")
        displayed_reports = ("national", "region", "country_type", "postcode", "quality", "audit")
        timestamps = []
        for name, modified_at in release["computed_at"].items():
            if name in displayed_reports:
                timestamps.append({"Analytical output": name, "File timestamp (UTC)": modified_at})
        st.dataframe(pd.DataFrame(timestamps), hide_index=True, width="stretch")
    with st.expander("Annual quality figures and download"):
        export_table(pd.DataFrame(evidence["quality"]["rows"]), "quality-by-year-category")


def main():
    """Verify data once per rerun, then dispatch to the selected page.

    Stop before drawing results when verification fails. User-facing errors are
    safe messages from the data layer, rather than raw connection exceptions.
    """
    st.set_page_config(page_title=TITLE, layout="wide", initial_sidebar_state="expanded")
    st.markdown(LAYOUT, unsafe_allow_html=True)
    st.title(TITLE)
    st.sidebar.header("Explore the market")
    page = st.sidebar.radio("Analysis page", PAGES, label_visibility="collapsed",
                            format_func=lambda value: "Data quality & methods" if value == PAGES[-1] else value)
    population = "A"
    # Map calculations use their documented Category A scope; methodology shows
    # the full audit. Annual charts and full-history rankings can switch cohorts.
    if page in PAGES[:4] or page in {"Top 10 rankings", "Budget explorer"}:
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
        national(national_rows, population, evidence)
    elif page == PAGES[1]:
        st.header(page)
        level = st.sidebar.radio("Geography", ("region", "country"), format_func=str.title, horizontal=True)
        if level == "region":
            rows = evidence["region"]["rows"]
        else:
            rows = [row for row in evidence["country_type"]["rows"] if row["reporting_level"] == "country"]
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
    elif page == "Budget explorer":
        buyer_tools_view.show_budget(live_signature(live), population)
    elif page == "Local housing context":
        housing_context_view.show_context(live_signature(live), evidence["country_type"]["rows"])
    elif page == "Top 10 rankings":
        rankings_view.show_rankings(live_signature(live), population)
    else:
        methodology(live, evidence, release)


if __name__ == "__main__":
    main()
