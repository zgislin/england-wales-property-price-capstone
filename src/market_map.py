"""Map regional medians with the same populations and release as the dashboard.

Recorded prices and projected prices carry separate labels because projections
extend a historical trend rather than describe transactions that have happened.
"""

import json

import pandas as pd
import plotly.express as px
import psycopg
import streamlit as st

from .database import ConfigurationError, ROOT, connect, connect_dashboard, verify_target
from .dashboard_charts import pounds
from .dashboard_data import LOW_VOLUME

PRICE = "Median sale price"
GROWTH = "Annual price change"
REGION_SOURCE = "https://www.data.gov.uk/dataset/f1503a81-0875-4ebc-9be5-bbea18488137/regions-december-2024-boundaries-en-buc"
COUNTRY_SOURCE = "https://www.data.gov.uk/dataset/8580e329-83c9-4646-bf93-d0411f00c53a/countries-december-2024-boundaries-uk-buc"


@st.cache_data(max_entries=64)
def priciest_postcode(year, release_signature):
    """Cache a costly ranking by year and release so a new release invalidates it.

    ``release_signature`` is intentionally part of Streamlit's cache key even
    though the SQL function only needs the year.
    """
    with connect_dashboard() as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        connection.execute("SET LOCAL statement_timeout = '20s'")
        return connection.execute("SELECT * FROM analytics.priciest_postcode(%s)", (year,)).fetchone()


@st.cache_data(max_entries=64)
def quarterly_sales(year, release_signature):
    """Cache all quarters together so changing quarters avoids another fact scan.

    The release signature also keeps cached counts separate across releases.
    """
    with connect_dashboard() as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        connection.execute("SET LOCAL statement_timeout = '60s'")
        return connection.execute("SELECT * FROM analytics.quarterly_region_sales(%s)", (year,)).fetchall()


def show_sales_volume(rows, year, last_year, release_signature):
    """Use recorded counts only; the price trend does not predict sales volume."""
    st.subheader("Regional sales volume")
    if year > last_year:
        st.info("Sales volume is available for recorded years through " + str(last_year) + ".")
        return

    period = st.selectbox("Sales period", ("Full year", "Q1", "Q2", "Q3", "Q4"))
    if period == "Full year":
        counts = [(row["group_name"], row["transaction_count"]) for row in rows
                  if row["sale_year"] == year and row["population"] == "A" and row["group_name"]]
        label = str(year)
    else:
        try:
            quarters = quarterly_sales(year, release_signature)
        except psycopg.errors.UndefinedFunction:
            st.info("To enable quarterly sales counts, run python -m src.market_map.")
            return
        except (ConfigurationError, psycopg.Error):
            st.warning("Quarterly sales counts are temporarily unavailable.")
            return
        counts = [(region, sales) for quarter, region, sales in quarters if quarter == int(period[1])]
        label = f"{period} {year}"

    if not counts:
        st.info(f"No regional sales were recorded in {label}.")
        return
    highest = max(sales for _, sales in counts)
    # Report every tied leader, rather than whichever happened to sort first.
    leaders = ", ".join(sorted(region for region, sales in counts if sales == highest))
    st.metric("Most sales", leaders)
    st.caption(f"{highest:,} recorded Category A sales · {label}")


def regional_series(rows):
    """Extend each region's five-year compound median growth for three years.

    Use Category A groups with enough sales, then match each observation to the
    preceding calendar year. A missing year leaves annual growth unavailable.
    """
    observed = pd.DataFrame(rows)
    observed = observed.loc[
        observed["population"].eq("A")
        & observed["group_name"].notna()
        & observed["transaction_count"].ge(LOW_VOLUME),
        ["group_key", "group_name", "sale_year", "median_nominal_gbp"],
    ].rename(columns={"median_nominal_gbp": PRICE})
    # The source's Wales region placeholder maps to the Wales country boundary.
    observed["group_key"] = observed["group_key"].replace({"W99999999": "W92000004"})
    observed[PRICE] = observed[PRICE].astype(float)
    last_year = int(observed["sale_year"].max())
    observed["Series"] = "Recorded"

    # Require both exact endpoints; do not silently shorten the five-year window.
    base = observed[observed["sale_year"].eq(last_year)].merge(
        observed.loc[observed["sale_year"].eq(last_year - 5), ["group_key", PRICE]],
        on="group_key", suffixes=("", "_start"), validate="one_to_one",
    )
    annual_factor = (base[PRICE] / base[f"{PRICE}_start"]) ** (1 / 5)
    projected = [
        base[observed.columns].assign(sale_year=last_year + step, Series="Projection",
                                      **{PRICE: base[PRICE] * annual_factor ** step})
        for step in range(1, 4)
    ]
    series = pd.concat([observed, *projected], ignore_index=True)
    # Shift the year key before joining, so gaps cannot compare nonadjacent years.
    prior = series[["group_key", "sale_year", PRICE]].assign(sale_year=lambda data: data["sale_year"] + 1)
    series = series.merge(prior, on=["group_key", "sale_year"], how="left",
                          suffixes=("", "_prior"), validate="one_to_one")
    series[GROWTH] = (series[PRICE] / series.pop(f"{PRICE}_prior") - 1) * 100
    return series, last_year


def show(rows, release_signature):
    """Keep one colour scale across years so a slider move preserves comparisons."""
    st.header("Housing market map")
    st.caption("England and Wales · Category A sales · nominal prices")
    series, last_year = regional_series(rows)
    measure = st.radio("Map colours", (GROWTH, PRICE), horizontal=True)

    # Reserve the map's position before creating the controls that supply its values.
    map_slot = st.empty()
    year = st.slider("Sale year", int(series["sale_year"].min()), last_year + 3, last_year,
                     help=f"Recorded sales end in {last_year}. Later years are projections.")
    projected = year > last_year
    selected = series[series["sale_year"].eq(year)]
    boundaries = json.loads((ROOT / "src/region_boundaries.geojson").read_text(encoding="utf-8"))
    scale = series[measure].dropna()
    limit = float(scale.abs().max())
    colour_range = (-limit, limit) if measure == GROWTH else (0, limit)
    figure = px.choropleth_map(
        selected, geojson=boundaries, locations="group_key", color=measure, hover_name="group_name",
        hover_data={"group_key": False, PRICE: ":,.0f", GROWTH: ":+.1f", "Series": True},
        labels={PRICE: "Median sale price (£)", GROWTH: "Annual price change (%)"},
        color_continuous_scale="RdBu_r" if measure == GROWTH else "YlOrRd",
        range_color=colour_range, center={"lat": 52.7, "lon": -2.15}, zoom=4.9,
        map_style="white-bg", opacity=0.85,
        title=f"{year} • {'Projection' if projected else 'Recorded sales'}",
    )
    if selected[measure].isna().all():
        # The first observed year has no prior year; show a neutral map, not 0%.
        figure.update_traces(z=[0] * len(selected), showscale=False,
                             colorscale=[[0, "#d7dce2"], [1, "#d7dce2"]],
                             coloraxis=None, hovertemplate="%{hovertext}<extra>No prior year</extra>")
    figure.update_layout(height=490, margin={"l": 0, "r": 0, "t": 40, "b": 0},
                         coloraxis_colorbar_ticksuffix="%" if measure == GROWTH else "",
                         coloraxis_colorbar_tickprefix="£" if measure == PRICE else "")
    map_slot.plotly_chart(figure, width="stretch")

    price, postcode, inflation = st.columns(3)
    expensive = selected.loc[selected[PRICE].idxmax()]
    price.metric("Most expensive region", expensive["group_name"],
                 help="Region with the highest median price paid.")
    price.caption(pounds(expensive[PRICE]))
    increases = selected.dropna(subset=[GROWTH])
    if increases.empty:
        inflation.metric("Highest annual price change", "Unavailable")
        inflation.caption("Requires a preceding year in the release.")
    else:
        fastest = increases.loc[increases[GROWTH].idxmax()]
        inflation.metric("Highest annual price change", fastest["group_name"])
        inflation.caption(f"{fastest[GROWTH]:+.1f}% compared with {year - 1}")

    if projected:
        postcode.metric("Most expensive full postcode", "Unavailable")
        postcode.caption("Projections are available at regional level.")
    else:
        try:
            result = priciest_postcode(year, release_signature)
        except psycopg.errors.UndefinedFunction:
            postcode.info("To enable full-postcode rankings, run python -m src.market_map.")
        except (ConfigurationError, psycopg.Error):
            postcode.warning("The full-postcode ranking is temporarily unavailable.")
        else:
            if result:
                key, median, count = result
                postcode.metric("Most expensive full postcode", f"{key[:-3]} {key[-3:]}")
                postcode.caption(f"{pounds(median)} median · {count:,} sales")
            else:
                postcode.metric("Most expensive full postcode", "Unavailable")
                postcode.caption("Requires at least 30 recorded sales in one postcode.")

    show_sales_volume(rows, year, last_year, release_signature)
    st.caption(f"Price rankings require at least {LOW_VOLUME} sales. Annual change compares consecutive nominal medians.")
    st.caption("Projections extend each region’s five-year compound growth rate for three years. "
               "They assume that recent growth continues.")
    st.caption(f"Boundaries: [ONS England regions]({REGION_SOURCE}) and [UK countries]({COUNTRY_SOURCE}), "
               "December 2024. Contains OS data © Crown copyright and database right 2024.")


def main():
    """Verify the local target before installing limited-access map queries."""
    with connect() as connection:
        verify_target(connection)
        connection.execute((ROOT / "sql/ddl/market_map.sql").read_text(encoding="utf-8"))
    print("Housing market map queries installed.")


if __name__ == "__main__":
    main()
