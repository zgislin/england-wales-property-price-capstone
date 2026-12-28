"""Present four small, full-history rankings without querying raw sales.

The loader owns the ranking rules and verifies the precomputed release. This
module only labels and formats its rows, so changing a dashboard control never
starts an expensive scan of the historical sales. Keeping the view separate also
lets the main dashboard load it only when the rankings page is selected.
"""

from decimal import Decimal
from html import escape
from textwrap import shorten

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .dashboard_charts import percentage, pounds, style
from .dashboard_data import DashboardDataError, POPULATIONS


def format_postcode(value):
    """Make a full postcode readable whether its cache key contains a space."""
    key = "".join(value.split()).upper()
    return f"{key[:-3]} {key[-3:]}"


def format_home(row):
    """Keep the unit and full postcode visible so different homes stay distinct."""
    return ", ".join(part for part in (
        row["unit"], row["house"], row["street"], format_postcode(row["postcode"]),
    ) if part)


def export_ranking(rows, columns, name, population):
    """Offer the same labelled rows on screen and in a spreadsheet-friendly CSV.

    Supplying column names keeps an empty result understandable. The ten-row
    limit belongs to the published ranking; this final cap also bounds the view.
    """
    frame = pd.DataFrame(rows[:10], columns=columns)
    with st.expander("View full ranking and download"):
        st.dataframe(frame, hide_index=True, width="stretch")
        st.download_button(
            "Download table (.csv)", frame.to_csv(index=False).encode("utf-8-sig"),
            f"top_10_{name}_{population.lower()}.csv", "text/csv",
            key=f"rankings_{name}_{population}",
        )


def compact_pounds(value):
    """Use short chart labels; exact pound amounts remain in hover and downloads."""
    for threshold, suffix in ((1000000000, "bn"), (1000000, "m"), (1000, "k")):
        if value >= threshold:
            return f"£{value / threshold:,.2f}{suffix}"
    return f"£{value:,.0f}"


def ranking_chart(rows, measure, colour, *, money=False, postcodes=False):
    """Plot the published order with a zero baseline and complete hover identities.

    Rank is the axis key because shortened address labels can look identical.
    Hover text retains the full unit and address, while visible labels stay short
    enough for a laptop. Every bar uses the actual ranking measure, including £
    increases rather than percentages in the growth comparison.
    """
    if not rows:
        st.info("No eligible records are available for this ranking.")
        return
    labels, hover, values, value_labels = [], [], [], []
    for number, row in enumerate(rows[:10], 1):
        full_label = format_postcode(row["postcode"]) if postcodes else format_home(row)
        if postcodes:
            label = f"{number:02d}  {full_label}"
        else:
            address = ", ".join(part for part in (row["unit"], row["house"], row["street"]) if part)
            label = f"{number:02d}  {escape(shorten(address, width=42, placeholder='…'))}<br>{format_postcode(row['postcode'])}"
        value = row[measure]
        labels.append(label)
        values.append(value)
        value_labels.append(compact_pounds(value) if money else f"{value:,}")
        detail = f"<b>#{number} · {escape(full_label)}</b><br>"
        detail += (pounds(value) if money else f"{value:,} recorded sales")
        if measure == "price_increase_gbp":
            detail += (f"<br>{row['first_sale_date']}: {pounds(row['first_price_gbp'])}"
                       f"<br>{row['last_sale_date']}: {pounds(row['last_price_gbp'])}"
                       f"<br>Change: {percentage(Decimal(str(row['price_increase_pct'])))}")
        elif measure == "price_gbp":
            detail += f"<br>Sale date: {row['sale_date']}"
        hover.append(detail)
    positions = list(range(len(values)))
    figure = go.Figure(go.Bar(
        x=values, y=positions, orientation="h", text=value_labels, textposition="outside",
        cliponaxis=False, marker=dict(color=colour, opacity=[1] + [0.65] * (len(values) - 1)),
        customdata=hover, hovertemplate="%{customdata}<extra></extra>",
    ))
    figure.update_yaxes(tickmode="array", tickvals=positions, ticktext=labels,
                        autorange="reversed", automargin=True, showgrid=False, title=None)
    figure.update_xaxes(rangemode="tozero", range=[0, max(values) * 1.22],
                        tickprefix="£" if money else "", tickformat="~s" if money else ",d",
                        title="Nominal increase (£)" if measure == "price_increase_gbp" else
                              "Recorded sale price (£)" if money else "Recorded sales")
    figure = style(figure, height=max(260, len(values) * (50 if not postcodes else 36) + 90))
    figure.update_layout(margin=dict(l=8, r=80, t=12, b=45), showlegend=False, bargap=0.3)
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def ranking_highlights(rankings):
    """Summarise each independent leader without implying a national average."""
    st.markdown("**The leaders at a glance**")
    cards = (
        ("Home sales", "most_traded_homes", "sale_count", False),
        ("Postcode", "busiest_full_postcodes", "sale_count", False),
        ("£ increase", "largest_price_increases", "price_increase_gbp", True),
        ("Sale price", "most_expensive_homes", "price_gbp", True),
    )
    for panel, (title, kind, measure, money) in zip(st.columns(4), cards):
        rows = rankings[kind]
        with panel:
            with st.container(border=True):
                value = rows[0][measure] if rows else None
                label = "Unavailable" if value is None else compact_pounds(value) if money else f"{value:,} sales"
                st.metric(title, label)
                st.caption(format_postcode(rows[0]["postcode"]) if rows else "No eligible records")
    st.caption("Each card describes a ranking leader across the full history. These are extreme recorded values, not typical home prices.")


def leader_summary(rows, measure, *, postcodes=False):
    """Explain the leading observation in one sentence without inventing market demand."""
    if not rows:
        return
    leader = rows[0]
    name = format_postcode(leader["postcode"]) if postcodes else format_home(leader)
    if measure == "sale_count":
        st.write(f"**{name}** leads with **{leader[measure]:,} recorded sales** during 1995–2025.")
    elif measure == "price_increase_gbp":
        st.write(f"**{name}** rose by **{compact_pounds(leader[measure])}**, from "
                 f"{pounds(leader['first_price_gbp'])} on {leader['first_sale_date']} to "
                 f"{pounds(leader['last_price_gbp'])} on {leader['last_sale_date']}.")
    else:
        st.write(f"**{name}** recorded the highest sale: **{compact_pounds(leader[measure])}** "
                 f"on {leader['sale_date']}.")
    if len(rows) > 1:
        difference = leader[measure] - rows[1][measure]
        if difference == 0:
            st.caption("The first two records tie on this measure; postcode and address determine their displayed order.")
        else:
            gap = compact_pounds(difference) if measure != "sale_count" else f"{difference:,} recorded sales"
            st.caption(f"Lead over second place: {gap}.")


def show_rankings(signature, population):
    """Display cached rankings for one population across the complete release.

    Read only when this page is selected. A missing or stale cache must show the
    loader's setup guidance; silently substituting another cohort or calculating
    a ranking during an interactive request could mislead the visitor.
    """
    from .property_rankings import load_rankings

    st.header("Top 10 rankings")
    st.caption(
        f"Full history: 1995–2025 · {POPULATIONS[population]} · England and Wales · "
        "Residential sales (detached, semi-detached, terraced and flats)"
    )
    st.caption(
        "These rankings use the full history, independently of year selections on other pages. "
        "Prices and increases are in nominal pounds."
    )
    try:
        rankings = load_rankings(signature, population)
    except DashboardDataError as error:
        st.error(str(error))
        return

    st.write("Explore the most frequently sold homes, the busiest postcodes and the largest recorded prices and gains. "
             "Longer bars mean a larger value; hover for exact amounts and full addresses.")
    ranking_highlights(rankings)

    with st.expander("How to read these rankings"):
        st.write(
            "Only records with a known full postcode and a house number or name are included. "
            "A home is identified by its full postcode, house number or name, flat or unit, and street. "
            "Address changes can split a home's history across recorded addresses."
        )
        st.write(
            "A price increase compares the earliest and latest recorded sales of the same home. "
            "Only positive increases appear. The percentage gives context; the ranking uses the "
            "pound increase. Homes with conflicting prices on either endpoint date are excluded. "
            "Inflation, renovations and other property changes are not accounted for."
        )

    activity, places, gains, prices = st.tabs(["Home sales", "Postcodes", "Price increases", "Highest prices"])

    with activity:
        st.subheader("Most-traded homes")
        st.caption("Homes ranked by the number of recorded sales across 1995–2025.")
        leader_summary(rankings["most_traded_homes"], "sale_count")
        ranking_chart(rankings["most_traded_homes"], "sale_count", "#087F83")
        rows = [{
            "Rank": rank, "Home": format_home(row), "Recorded sales": row["sale_count"],
        } for rank, row in enumerate(rankings["most_traded_homes"], start=1)]
        export_ranking(rows, ["Rank", "Home", "Recorded sales"], "most_traded_homes", population)

    with places:
        st.subheader("Busiest full postcodes")
        st.caption("Full postcodes ranked by the number of eligible recorded residential sales across 1995–2025.")
        leader_summary(rankings["busiest_full_postcodes"], "sale_count", postcodes=True)
        ranking_chart(rankings["busiest_full_postcodes"], "sale_count", "#335B99", postcodes=True)
        rows = [{
            "Rank": rank, "Full postcode": format_postcode(row["postcode"]),
            "Recorded sales": row["sale_count"],
        } for rank, row in enumerate(rankings["busiest_full_postcodes"], start=1)]
        export_ranking(rows, ["Rank", "Full postcode", "Recorded sales"],
                       "busiest_full_postcodes", population)

    with gains:
        st.subheader("Largest positive price increases")
        st.caption(
            "Homes ranked by nominal pound increase from their earliest to latest recorded sale. "
            "Both sales fall within 1995–2025."
        )
        leader_summary(rankings["largest_price_increases"], "price_increase_gbp")
        ranking_chart(rankings["largest_price_increases"], "price_increase_gbp", "#B56A17", money=True)
        rows = [{
            "Rank": rank, "Home": format_home(row),
            "Earliest sale date": row["first_sale_date"], "Earliest price": pounds(row["first_price_gbp"]),
            "Latest sale date": row["last_sale_date"], "Latest price": pounds(row["last_price_gbp"]),
            "Increase (£)": pounds(row["price_increase_gbp"]),
            "Increase (%)": percentage(Decimal(str(row["price_increase_pct"]))),
        } for rank, row in enumerate(rankings["largest_price_increases"], start=1)]
        export_ranking(rows, ["Rank", "Home", "Earliest sale date", "Earliest price",
                             "Latest sale date", "Latest price", "Increase (£)", "Increase (%)"],
                       "largest_price_increases", population)

    with prices:
        st.subheader("Most-expensive homes")
        st.caption("One row per home, ranked by its highest recorded nominal sale price during 1995–2025.")
        leader_summary(rankings["most_expensive_homes"], "price_gbp")
        ranking_chart(rankings["most_expensive_homes"], "price_gbp", "#7452A3", money=True)
        rows = [{
            "Rank": rank, "Home": format_home(row), "Sale date": row["sale_date"],
            "Highest recorded price": pounds(row["price_gbp"]),
        } for rank, row in enumerate(rankings["most_expensive_homes"], start=1)]
        export_ranking(rows, ["Rank", "Home", "Sale date", "Highest recorded price"],
                       "most_expensive_homes", population)
