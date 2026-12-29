"""Make recorded homes directly selectable and keep postcode evidence visible.

Address buttons and the optional table store the complete home identity,
including its unit and postcode. The sidebar selector also supports keyboard
navigation. All controls select the same home without mixing postcode histories.
"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .dashboard_charts import pounds, style
from .dashboard_data import POPULATIONS
from .property_sales import latest_postcode_median


def choose_row(table_key, selector_key, identities):
    """Apply a row selection before the linked selector is recreated on rerun."""
    selected = st.session_state[table_key]["selection"]["rows"]
    if selected and 0 <= selected[0] < len(identities):
        st.session_state[selector_key] = identities[selected[0]]


def choose_home(selector_key, identity):
    """Make the clicked address the same selection used by keyboard navigation."""
    st.session_state[selector_key] = identity


def home_list(homes, table_key, selector_key, *, include_postcode=True):
    """Present one clickable row per home, with a stable identity behind each row.

    Streamlit reports positions in the original dataframe even after a visitor
    sorts its displayed columns. Keep identities in that same original order.
    """
    identities, display = [], []
    for home in homes:
        key = home["postcode"]
        address = (home["house"], home["unit"], home["street"])
        identities.append((key, *address) if include_postcode else address)
        display.append({
            "House number or name": home["house"], "Flat or unit": home["unit"],
            "Street": home["street"], "Postcode": f"{key[:-3]} {key[-3:]}",
        })
    with st.container(border=True):
        st.markdown("**Choose a home to explore**")
        st.caption("Click a home to open its price history and latest postcode median. "
                   "You can also use the home selector in the sidebar.")
        with st.container(height=300, border=False):
            for number, (home, identity) in enumerate(zip(homes, identities)):
                address = ", ".join(part for part in (home["unit"], home["house"], home["street"]) if part)
                postcode = home["postcode"]
                label = f"{address} · {postcode[:-3]} {postcode[-3:]}"
                selected = st.session_state.get(selector_key) == identity
                st.button(label, key=f"{table_key}_open_{number}", width="stretch",
                          type="primary" if selected else "secondary",
                          on_click=choose_home, args=(selector_key, identity))
        with st.expander("View address table"):
            st.dataframe(
                pd.DataFrame(display), hide_index=True, width="stretch", height=320,
                key=table_key, on_select=lambda: choose_row(table_key, selector_key, identities),
                selection_mode="single-row",
            )


def home_summary(key, address, history, postcode_rows, population):
    """Put the observed home price and dated full-postcode median side by side."""
    latest = history[0]
    median = latest_postcode_median(postcode_rows)
    label = f"{key[:-3]} {key[-3:]}"
    with st.container(border=True):
        st.caption(f"SELECTED HOME · {label} · {POPULATIONS[population]}")
        st.subheader(", ".join(part for part in (address[1], address[0], address[2], label) if part))
        sale, local, count = st.columns(3)
        sale.metric("Last recorded sale", pounds(latest["price_gbp"]))
        sale.caption(f"Sold {latest['sale_date']:%d %B %Y}")
        local.metric("Latest postcode median", pounds(median["median_gbp"]) if median else "Unavailable")
        local.caption(f"{label} · calendar year {median['year']}" if median else f"No recorded sales for {label}")
        count.metric("Supporting sales", f"{median['sale_count']:,}" if median else "0")
        count.caption("Recorded sales in that full postcode and year")
        if median:
            st.caption(f"Latest available annual median: {median['year']} · nominal prices · "
                       f"latest sale in that year: {median['latest_sale_date']:%d %b %Y}. "
                       f"The release ends in 2025. This postcode figure describes properties that sold; "
                       "it is not a current valuation of this home.")
            if median["sale_count"] < 30:
                st.caption(f"Small sample: only {median['sale_count']} sales support this postcode median.")
    if len({row['sale_date'] for row in history}) > 1:
        points = sorted(history, key=lambda row: row['sale_date'])
        figure = go.Figure(go.Scatter(
            x=[row['sale_date'] for row in points], y=[row['price_gbp'] for row in points],
            mode="markers", marker=dict(color="#087F83", size=10),
            hovertemplate="%{x|%d %b %Y}<br>Recorded price £%{y:,.2f}<extra></extra>",
        ))
        figure.update_xaxes(title=None)
        figure.update_yaxes(title="Recorded sale price", tickprefix="£", tickformat=",.0f")
        st.markdown("**This home's recorded sale prices**")
        st.plotly_chart(style(figure, height=250), width="stretch")
        st.caption("Each dot is a recorded sale of this home. Values between sales are unobserved.")
