"""Present four small, full-history rankings without querying raw sales.

The loader owns the ranking rules and verifies the precomputed release. This
module only labels and formats its rows, so changing a dashboard control never
starts an expensive scan of the historical sales. Keeping the view separate also
lets the main dashboard load it only when the rankings page is selected.
"""

from decimal import Decimal

import pandas as pd
import streamlit as st

from .dashboard_charts import percentage, pounds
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
    st.dataframe(frame, hide_index=True, width="stretch")
    st.download_button(
        "Download table (.csv)", frame.to_csv(index=False).encode("utf-8-sig"),
        f"top_10_{name}_{population.lower()}.csv", "text/csv",
        key=f"rankings_{name}_{population}",
    )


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

    st.subheader("Most-traded homes")
    st.caption("Homes ranked by the number of recorded sales across 1995–2025.")
    rows = [{
        "Rank": rank, "Home": format_home(row), "Recorded sales": row["sale_count"],
    } for rank, row in enumerate(rankings["most_traded_homes"], start=1)]
    export_ranking(rows, ["Rank", "Home", "Recorded sales"], "most_traded_homes", population)

    st.subheader("Busiest full postcodes")
    st.caption("Full postcodes ranked by the number of eligible recorded residential sales across 1995–2025.")
    rows = [{
        "Rank": rank, "Full postcode": format_postcode(row["postcode"]),
        "Recorded sales": row["sale_count"],
    } for rank, row in enumerate(rankings["busiest_full_postcodes"], start=1)]
    export_ranking(rows, ["Rank", "Full postcode", "Recorded sales"],
                   "busiest_full_postcodes", population)

    st.subheader("Largest positive price increases")
    st.caption(
        "Homes ranked by nominal pound increase from their earliest to latest recorded sale. "
        "Both sales fall within 1995–2025."
    )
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

    st.subheader("Most-expensive homes")
    st.caption("One row per home, ranked by its highest recorded nominal sale price during 1995–2025.")
    rows = [{
        "Rank": rank, "Home": format_home(row), "Sale date": row["sale_date"],
        "Highest recorded price": pounds(row["price_gbp"]),
    } for rank, row in enumerate(rankings["most_expensive_homes"], start=1)]
    export_ranking(rows, ["Rank", "Home", "Sale date", "Highest recorded price"],
                   "most_expensive_homes", population)
