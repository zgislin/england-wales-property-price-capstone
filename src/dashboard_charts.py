"""Prepare validated results for display without changing their meaning.

The database and audit modules calculate the business figures. These helpers
select the requested population, compare exact exported medians, and format the
results for Pandas and Plotly. Decimal arithmetic stays in the calculation step;
conversion to float happens only when a table or chart needs display coordinates.
"""

from decimal import Decimal

import pandas as pd
import plotly.express as px

from .business_validation import growth
from .dashboard_data import LOW_VOLUME, POPULATIONS

PALETTE = ["#155E75", "#A34619", "#51469D", "#24805D", "#9D3B78",
           "#335B99", "#805815", "#4E5969", "#276C2D", "#A53144", "#537079"]
PRICE_LABELS = {"nominal": "Nominal price", "real": "Real price (March 2026 pounds)"}
PRICE_COLOURS = {PRICE_LABELS["nominal"]: "#233B63", PRICE_LABELS["real"]: "#087F83"}


def pounds(value):
    """Keep missing prices distinct from a real price of zero."""
    if pd.isna(value):
        return "Unavailable"
    return f"£{Decimal(str(value)):,.2f}"


def percentage(value):
    """Format an already calculated percentage, preserving missing observations."""
    if pd.isna(value):
        return "Unavailable"
    return f"{value:,.2f}%"


def annual_rows(rows, population, start=None, end=None):
    """Select one population and, optionally, a supported inclusive year range.

    Validate both endpoints against this population's actual observations. Some
    compact exports contain only comparison years, so a year in the national
    data is not automatically available for every other chart.
    """
    if population not in POPULATIONS:
        raise ValueError("Unsupported reporting population.")
    matching = [row for row in rows if row["population"] == population]
    years = {row["sale_year"] for row in matching}
    if start is None:
        return matching

    if start not in years or end not in years or start > end:
        raise ValueError("Choose an ordered pair of available years.")
    return [row for row in matching if start <= row["sale_year"] <= end]


def compare(rows, start, end, measure):
    """Compare each group's own endpoint medians and explain unranked results.

    Counts below LOW_VOLUME are retained for inspection but are not eligible for
    ranking. A missing observation is not treated as zero, and subgroup medians
    are never averaged to construct an overall median.
    """
    groups = {}
    column = f"median_{measure}_gbp"
    for row in rows:
        if row["sale_year"] in (start, end):
            groups.setdefault(row["group_key"], {})[row["sale_year"]] = row
    result = []
    for group_key, endpoints in groups.items():
        first = endpoints.get(start, {})
        last = endpoints.get(end, {})
        earlier_price = first.get(column)
        later_price = last.get(column)
        first_count = first.get("transaction_count")
        last_count = last.get("transaction_count")
        change = growth(later_price, earlier_price)
        status = "Eligible"
        if group_key is None:
            status = "Unknown geography"
        elif first_count is None or last_count is None or change is None:
            status = "Missing endpoint"
        elif min(first_count, last_count) < LOW_VOLUME:
            status = "Low volume"

        # Use exact decimal subtraction before converting the displayed result.
        price_change = None
        if change is not None:
            price_change = float(Decimal(later_price) - Decimal(earlier_price))
        result.append({
            "Group": (last or first)["group_name"] or "Unknown geography",
            "Start sales": first_count, "End sales": last_count,
            "Start median (£)": None if earlier_price is None else float(earlier_price),
            "End median (£)": None if later_price is None else float(later_price),
            "Change (£)": price_change,
            "Change (%)": None if change is None else float(change), "Comparison status": status,
        })
    return pd.DataFrame(result)


def price_points(rows, measures, *, grouped=False):
    """Make one chart point per observed year and requested price measure.

    Missing prices produce no point. Keeping sales counts on each point lets a
    viewer inspect the support for that median in the hover label.
    """
    points = []
    for row in sorted(rows, key=lambda row: row["sale_year"]):
        for measure in measures:
            column = f"median_{measure}_gbp"
            price = row[column]
            if price is None:
                continue
            if grouped:
                series = row["group_name"] or "Unknown geography"
            else:
                series = PRICE_LABELS[measure]
            points.append({
                "Year": row["sale_year"], "Series": series,
                "Median price": float(price), "Sales": row["transaction_count"],
            })
    return pd.DataFrame(points)


def style(figure, y_format=None, *, y_prefix=None, height=280):
    """Use a shared layout so page changes do not change how values are read."""
    figure.update_layout(
        margin=dict(l=8, r=14, t=12, b=10), height=height,
        font=dict(family="Segoe UI, Arial, sans-serif", size=13, color="#14253B"),
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        legend=dict(title_text="", orientation="h", y=-0.17, font=dict(size=12)),
        hoverlabel=dict(namelength=-1, bgcolor="#14253B", font_color="#FFFFFF"),
    )
    figure.update_xaxes(gridcolor="#E7EEF3", zerolinecolor="#91A6B4", title_standoff=6)
    figure.update_yaxes(gridcolor="#E7EEF3", zerolinecolor="#91A6B4", title_standoff=6)
    if y_format:
        figure.update_yaxes(tickformat=y_format)
    if y_prefix:
        figure.update_yaxes(tickprefix=y_prefix)
    return figure


def trend(points, *, endpoints=False):
    """Draw observed medians with prices and sales counts in the hover labels.

    Endpoint-only exports use separate points: connecting them would suggest a
    complete annual series that the export does not actually provide.
    """
    chart = px.scatter if endpoints else px.line
    chart_options = {}
    if not endpoints:
        chart_options["markers"] = True
    figure = chart(points, x="Year", y="Median price", color="Series",
                   color_discrete_sequence=PALETTE, color_discrete_map=PRICE_COLOURS,
                   custom_data=["Sales", "Series"], **chart_options)
    figure.update_traces(
        marker_size=9 if endpoints else 5,
        hovertemplate="<b>%{customdata[1]}</b> · %{x}<br>Median £%{y:,.2f}"
                      "<br>%{customdata[0]:,d} sales<extra></extra>",
    )
    if endpoints:
        figure.update_xaxes(tickmode="array", tickvals=sorted(points["Year"].unique()))
    else:
        figure.update_xaxes(tickformat="d")
    figure.update_yaxes(title=None)
    return style(figure, ",.0f", y_prefix="£")
