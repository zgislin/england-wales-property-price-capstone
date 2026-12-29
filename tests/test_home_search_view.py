"""Check clickable home identities and dated postcode medians using small evidence."""

from datetime import date
from decimal import Decimal

from streamlit.testing.v1 import AppTest

from src import home_search_view as view
from src.property_sales import latest_postcode_median


def test_postcode_median_uses_latest_observed_year_and_exact_even_midpoint():
    """An older high price must not contaminate the newest year's distribution."""
    rows = [
        {"sale_date": date(2020, 1, 1), "price_gbp": 900000},
        {"sale_date": date(2024, 1, 1), "price_gbp": 100001},
        {"sale_date": date(2024, 12, 1), "price_gbp": 200000},
        {"sale_date": date(2026, 1, 1), "price_gbp": 999999},
    ]
    result = latest_postcode_median(rows)
    assert result == {"year": 2024, "median_gbp": Decimal("150000.5"),
                      "sale_count": 2, "latest_sale_date": date(2024, 12, 1)}
    assert latest_postcode_median([]) is None


def test_row_callback_preserves_full_postcode_and_flat_identity(monkeypatch):
    """Clicking the second flat must choose its identity, not the neighbouring unit."""
    identities = [("LS11AA", "1", "FLAT 1", "HIGH STREET"),
                  ("LS101AA", "1", "FLAT 2", "HIGH STREET")]
    state = {"table": {"selection": {"rows": [1]}}}
    monkeypatch.setattr(view.st, "session_state", state)
    view.choose_row("table", "selector", identities)
    assert state["selector"] == identities[1]
    state["table"]["selection"]["rows"] = []
    view.choose_row("table", "selector", identities)
    assert state["selector"] == identities[1]


def test_home_summary_shows_postcode_evidence_even_for_a_home_with_one_sale():
    """The home's latest sale and its postcode's newer median have distinct dates."""
    app = AppTest.from_string('''
from datetime import date
from src.home_search_view import home_summary
history = [{"sale_date": date(2010, 1, 1), "price_gbp": 100000}]
rows = history + [{"sale_date": date(2025, 1, 1), "price_gbp": 300000},
                  {"sale_date": date(2025, 6, 1), "price_gbp": 400000}]
home_summary("LS11AA", ("1", "FLAT 2", "HIGH STREET"), history, rows, "A")
''').run()
    assert not app.exception
    metrics = {item.label: item.value for item in app.metric}
    assert metrics["Last recorded sale"] == "£100,000.00"
    assert metrics["Latest postcode median"] == "£350,000.00"
    assert metrics["Supporting sales"] == "2"
    assert any("calendar year 2025" in item.value for item in app.caption)
    assert any("FLAT 2" in item.value for item in app.subheader)


def test_clicking_an_address_updates_the_linked_home_selector():
    """The main result button must open the chosen flat without a sidebar action."""
    app = AppTest.from_string('''
import streamlit as st
from src.home_search_view import home_list
homes = [{"postcode": "LS11AA", "house": "1", "unit": "FLAT 1", "street": "HIGH STREET"},
         {"postcode": "LS101AA", "house": "1", "unit": "FLAT 2", "street": "HIGH STREET"}]
identities = [(row["postcode"], row["house"], row["unit"], row["street"]) for row in homes]
home_list(homes, "results", "chosen")
st.sidebar.selectbox("Selected home", identities, index=None, key="chosen")
if st.session_state.chosen:
    st.write("Opened " + " | ".join(st.session_state.chosen))
''').run()
    app.button[1].click().run()
    assert not app.exception and not app.warning
    assert app.sidebar.selectbox[0].value == ("LS101AA", "1", "FLAT 2", "HIGH STREET")
    assert any("Opened LS101AA | 1 | FLAT 2" in item.value for item in app.markdown)
    app.button[0].click().run()
    assert app.sidebar.selectbox[0].value == ("LS11AA", "1", "FLAT 1", "HIGH STREET")
