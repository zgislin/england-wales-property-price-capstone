"""Present dated official local statistics beside the project's sale evidence.

ONS affordability, rental estimates and the UK HPI use different periods and
methods. Keep their definitions and source links visible rather than treating
an area's typical rent or employee earnings as a measurement of one household.
"""

from decimal import Decimal

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from .dashboard_charts import pounds, style
from .dashboard_data import DashboardDataError
from .home_insights_view import show_repayments


def show_sources(context):
    """Make each published definition and refresh date available for checking."""
    with st.expander("Official sources and dates"):
        for source in context["sources"].values():
            st.markdown(f"[{source['name']}]({source['page']})")
            st.write(source["definition"])
            st.caption(f"Publication: {source.get('publication_date') or 'See source'} · "
                       f"Downloaded: {source['retrieved_at']}")


def show_area(context, year):
    """Display earnings and rents at their published local-authority grain."""
    st.subheader("Local affordability")
    affordability = context["affordability"]
    if affordability is None:
        st.info(f"No published affordability figures match this local authority and {year}.")
    else:
        price, earnings, ratio = st.columns(3)
        price.metric("ONS median purchase price", pounds(affordability["median_price_gbp"]))
        earnings.metric("Median annual employee earnings", pounds(affordability["median_earnings_gbp"]))
        value = affordability["price_to_earnings_ratio"]
        ratio.metric("Price-to-earnings ratio", f"{value:.2f}×" if value is not None else "Unavailable")
        st.caption(f"{year}: house prices cover the year ending September; earnings are gross annual "
                   "workplace-based earnings of full-time employees, measured in April. "
                   "These are individual employee earnings, rather than household income or a mortgage lending limit.")

    st.subheader("Local rental benchmark")
    rent = context["rent"]
    if rent is None:
        st.info(f"No published rental estimate matches this local authority and {year}.")
    else:
        st.metric("ONS average monthly private rent", pounds(rent["monthly_rent_gbp"]))
        st.caption(f"Reference month: {rent['period'][:7]} · Local-authority estimate for new and existing "
                   "tenancies. This is an area benchmark; a particular home's rent can differ.")
        labels = {
            "one_bed_gbp": "1 bedroom", "two_bed_gbp": "2 bedrooms",
            "three_bed_gbp": "3 bedrooms", "four_or_more_bed_gbp": "4+ bedrooms",
            "detached_gbp": "Detached", "semidetached_gbp": "Semi-detached",
            "terraced_gbp": "Terraced", "flat_gbp": "Flat/maisonette",
        }
        rows = []
        for field, label in labels.items():
            if rent.get(field) is not None:
                rows.append({"Published group": label, "Average monthly rent": pounds(rent[field])})
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def show_index(rows):
    """Chart only complete official index years and label them as index points."""
    st.subheader("Official house-price benchmark")
    if not rows:
        st.info("No complete official UK House Price Index years match this area.")
        return
    frame = pd.DataFrame({"Year": row["year"], "Official HPI": row["annual_mean_index"]} for row in rows)
    # Explicit empty years leave chart gaps instead of connecting over missing evidence.
    frame = frame.set_index("Year").reindex(range(frame["Year"].min(), frame["Year"].max() + 1)).reset_index()
    figure = px.line(frame, x="Year", y="Official HPI", markers=True)
    figure.update_xaxes(tickformat="d")
    st.plotly_chart(style(figure), width="stretch")
    st.caption("Annual mean of 12 published monthly UK HPI index values. The official index adjusts "
               "for differences in the homes sold between periods. It has its own reporting population "
               "and measures price movement in index points. A local sales median can move when the mix of sales changes.")
    st.download_button("Download official index (.csv)", frame.to_csv(index=False).encode("utf-8-sig"),
                       "official_house_price_index.csv", "text/csv", key="context_index_csv")


def show_country_comparison(rows, indices, country_code, country):
    """Rebase each country's observed median and official index at a shared year.

    Published country medians cover only specific years. Mark those observations
    individually instead of drawing an invented annual path between them.
    """
    medians = [row for row in rows if row["reporting_level"] == "country"
               and row["group_key"] == country_code and row["population"] == "A"
               and row["median_nominal_gbp"] is not None]
    common = {row["sale_year"] for row in medians} & {row["year"] for row in indices}
    if not common:
        return
    baseline = min(common)
    base_median = next(Decimal(str(row["median_nominal_gbp"])) for row in medians if row["sale_year"] == baseline)
    base_index = next(row["annual_mean_index"] for row in indices if row["year"] == baseline)
    if base_median <= 0 or base_index <= 0:
        return
    observed = sorted((row for row in medians if row["sale_year"] in common), key=lambda row: row["sale_year"])
    official = sorted((row for row in indices if row["year"] >= baseline), key=lambda row: row["year"])
    figure = go.Figure()
    figure.add_scatter(x=[row["year"] for row in official],
                       y=[100 * row["annual_mean_index"] / base_index for row in official],
                       name="Official UK HPI", mode="lines")
    figure.add_scatter(x=[row["sale_year"] for row in observed],
                       y=[float(100 * Decimal(str(row["median_nominal_gbp"])) / base_median) for row in observed],
                       name="Recorded nominal median · Category A", mode="markers",
                       customdata=[[row["transaction_count"]] for row in observed],
                       hovertemplate="%{x}: %{y:.1f}<br>%{customdata[0]:,} recorded sales<extra></extra>")
    figure.update_xaxes(title="Year", tickformat="d")
    figure.update_yaxes(title=f"Rebased trend ({baseline} = 100)")
    st.subheader(f"{country}: official trend and recorded sale medians")
    st.plotly_chart(style(figure), width="stretch")
    st.caption(f"Both series start at 100 in {baseline}. Median markers use this project's published "
               "Category A country observations. The official index adjusts for the mix of homes sold and "
               "uses its own population. Differences can reflect composition and methodology; markers "
               "show only years supported by the verified country export.")


def show_context(signature, country_rows=()):
    """Read a prepared compact context release, then select an observed authority."""
    from .housing_context import area_context, hpi_series, local_authorities

    st.header("Local housing context")
    st.caption("Official affordability, rent and house-price index statistics. Each result shows its own reference period.")
    try:
        authorities = local_authorities(signature)
    except DashboardDataError as error:
        st.error(str(error))
        return
    if not authorities:
        st.info("No local authorities are available in the prepared context release.")
        return
    labels = {row["code"]: row["name"] for row in authorities}
    codes = list(labels)
    initial = next((number for number, code in enumerate(codes) if labels[code] == "Leeds"), 0)
    authority = st.sidebar.selectbox("Local authority", codes, index=initial, format_func=labels.get, key="context_authority")
    year = st.sidebar.selectbox("Context year", range(2015, 2026), index=10, key="context_year")
    try:
        context = area_context(signature, authority, year)
        country = "Wales" if authority.startswith("W") else "England"
        country_code = "W92000004" if country == "Wales" else "E92000001"
        national = hpi_series(signature, country_code, 1995, year)
    except DashboardDataError as error:
        st.error(str(error))
        return
    st.subheader(f"{labels[authority]} · {year}")
    show_area(context, year)
    series_choice = st.radio("Official index geography", (labels[authority], country), horizontal=True)
    show_index(context["hpi"] if series_choice == labels[authority] else national)
    show_country_comparison(country_rows, national, country_code, country)
    affordability = context["affordability"]
    if affordability is not None and affordability["median_price_gbp"] is not None:
        st.caption("Use the published local median price for an editable borrowing-cost scenario.")
        show_repayments(affordability["median_price_gbp"], key="context")
        rent = context["rent"]
        if rent is not None:
            st.caption(f"Local monthly rent benchmark: {pounds(rent['monthly_rent_gbp'])}. "
                       "Mortgage repayments include loan principal; renting and owning also have different "
                       "upfront and ongoing costs. This comparison is not a property-specific rental valuation.")
    show_sources(context)


def show_home_context(signature, authority):
    """Offer dated area evidence for a selected home's matched local authority."""
    if not authority:
        return
    from .housing_context import area_context

    with st.expander("Official affordability and rents around this home"):
        try:
            context = area_context(signature, authority, 2025)
        except DashboardDataError:
            st.info("Official local housing context is currently unavailable.")
            return
        show_area(context, 2025)
        # Keep source links inside this existing panel rather than nesting panels.
        for source in context["sources"].values():
            st.caption(f"[{source['name']}]({source['page']}) · Publication: "
                       f"{source.get('publication_date') or 'See source'}")
