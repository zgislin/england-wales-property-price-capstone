"""Filter compact results and turn them into readable charts and comparisons."""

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
    """Display a monetary figure or a readable missing-value label."""
    return "Unavailable" if pd.isna(value) else f"£{Decimal(str(value)):,.2f}"


def percentage(value):
    """Display a percentage rounded to two decimal places."""
    return "Unavailable" if pd.isna(value) else f"{value:,.2f}%"


def annual_rows(rows, population, start=None, end=None):
    """Select one reporting population and a supported year range."""
    if population not in POPULATIONS:
        raise ValueError("Unsupported reporting population.")
    matching = [row for row in rows if row["population"] == population]
    years = {row["sale_year"] for row in matching}
    if start is not None and (start not in years or end not in years or start > end):
        raise ValueError("Choose an ordered pair of available years.")
    return matching if start is None else [row for row in matching if start <= row["sale_year"] <= end]


def compare(rows, start, end, measure):
    """Compare exact group medians and keep missing or low-volume groups visible."""
    groups = {}
    column = f"median_{measure}_gbp"
    for row in rows:
        if row["sale_year"] in (start, end):
            groups.setdefault(row["group_key"], {})[row["sale_year"]] = row
    result = []
    for key, endpoints in groups.items():
        first, last = endpoints.get(start, {}), endpoints.get(end, {})
        earlier, later = first.get(column), last.get(column)
        n_first, n_last = first.get("transaction_count"), last.get("transaction_count")
        change = growth(later, earlier)
        status = "Eligible"
        if key is None:
            status = "Unknown geography"
        elif n_first is None or n_last is None or change is None:
            status = "Missing endpoint"
        elif min(n_first, n_last) < LOW_VOLUME:
            status = "Low volume"
        result.append({
            "Group": (last or first)["group_name"] or "Unknown geography",
            "Start sales": n_first, "End sales": n_last,
            "Start median (£)": None if earlier is None else float(earlier),
            "End median (£)": None if later is None else float(later),
            "Change (£)": None if change is None else float(Decimal(later) - Decimal(earlier)),
            "Change (%)": None if change is None else float(change), "Comparison status": status,
        })
    return pd.DataFrame(result)


def price_points(rows, measures, *, grouped=False):
    """Convert exact exported decimal text to numeric chart coordinates only."""
    return pd.DataFrame([
        {"Year": row["sale_year"], "Series": (row["group_name"] or "Unknown geography")
         if grouped else PRICE_LABELS[measure], "Median price": float(row[column]),
         "Sales": row["transaction_count"]}
        for row in sorted(rows, key=lambda row: row["sale_year"])
        for measure in measures if row[column := f"median_{measure}_gbp"] is not None
    ])


def style(figure, y_format=None, *, y_prefix=None, height=280):
    """Give charts a shared layout with readable axes and legends."""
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
    """Draw an interactive trend using annual medians and hover sales counts."""
    chart = px.scatter if endpoints else px.line
    figure = chart(points, x="Year", y="Median price", color="Series",
                   color_discrete_sequence=PALETTE, color_discrete_map=PRICE_COLOURS,
                   custom_data=["Sales", "Series"], **({} if endpoints else {"markers": True}))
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
