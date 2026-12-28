"""Exercise the visitor journeys and dated official context, using small fixtures.

The opt-in live journey checks actual PostgreSQL output reaches the new pages.
Offline tests check labels, missing data and editable mortgage assumptions so
studying the interface does not require downloading the official workbooks.
"""

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src import housing_context
from src.dashboard_charts import pounds

ROOT = Path(__file__).resolve().parents[1]


def widget(elements, label):
    """Find a control by its visible label rather than its position in the layout."""
    return next(element for element in elements if element.label == label)


def official_fixture(year):
    """Use distinct periods and measures to catch accidental relabelling or filling."""
    return {
        "affordability": {"median_price_gbp": 250000, "median_earnings_gbp": 40000,
                          "price_to_earnings_ratio": 6.25} if year == 2025 else None,
        "rent": {"period": "2025-12-01", "monthly_rent_gbp": 1000, "two_bed_gbp": 900}
                if year == 2025 else None,
        "hpi": [{"year": 2023, "annual_mean_index": 100}, {"year": 2025, "annual_mean_index": 110}],
        "sources": {"fixture": {"name": "Official source fixture", "page": "https://www.ons.gov.uk/",
                                 "definition": "A dated area statistic.", "publication_date": "2026-12-16",
                                 "retrieved_at": "2026-12-27T12:00:00Z"}},
    }


def test_official_context_labels_periods_and_does_not_fill_a_missing_year(monkeypatch):
    """Changing to an unsupported year must remove the previous area's figures."""
    calls = []
    monkeypatch.setattr(housing_context, "local_authorities", lambda signature: [
        {"code": "E08000035", "name": "Leeds"}, {"code": "W06000015", "name": "Cardiff"},
    ])
    monkeypatch.setattr(housing_context, "area_context", lambda signature, code, year: official_fixture(year))

    def national(signature, code, start, end):
        """Record the selected country's code without reading a cache or network."""
        calls.append(code)
        return [{"year": 2025, "annual_mean_index": 120}]

    monkeypatch.setattr(housing_context, "hpi_series", national)
    app = AppTest.from_string("from src.housing_context_view import show_context\nshow_context('fixture')").run()
    assert not app.exception and not app.error
    assert widget(app.metric, "Price-to-earnings ratio").value == "6.25×"
    assert widget(app.metric, "ONS average monthly private rent").value == "£1,000.00"
    assert any("2025-12" in element.value for element in app.caption)
    # The gap year is deliberately present as an empty exported index observation.
    chart = next(element for element in app.get("plotly_chart"))
    assert chart is not None
    widget(app.sidebar.selectbox, "Local authority").set_value("W06000015")
    app.run()
    assert calls[-1] == "W92000004"
    assert "Wales" in widget(app.radio, "Official index geography").options
    widget(app.sidebar.selectbox, "Context year").set_value(2015)
    app.run()
    assert not app.exception
    assert not any(element.label == "Price-to-earnings ratio" for element in app.metric)
    assert any("2015" in element.value for element in app.info)


def test_repayment_view_recalculates_zero_interest_and_full_deposit():
    """The visible result must respond to the visitor's assumptions."""
    app = AppTest.from_string("from src.home_insights_view import show_repayments\nshow_repayments(120000)").run()
    widget(app.number_input, "Mortgage interest rate (%)").set_value(0.0)
    widget(app.number_input, "Repayment deposit (%)").set_value(0.0)
    widget(app.number_input, "Mortgage term (years)").set_value(10)
    app.run()
    assert widget(app.metric, "Illustrative monthly repayment").value == "£1,000.00"
    widget(app.number_input, "Repayment deposit (%)").set_value(100.0)
    app.run()
    assert widget(app.metric, "Illustrative monthly repayment").value == "£0.00"


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1", reason="requires prepared local buyer tools and official context")
def test_live_budget_context_and_comparable_sales_journey():
    """Confirm real query counts and selected-home identities reach the integrated app."""
    from src.buyer_tools import budget_summary, comparables
    from src.dashboard_data import live_signature, load_release
    from src.property_sales import search_homes

    signature = live_signature(load_release()[0])
    expected = budget_summary(signature, "district", "LS1", "A", 2021, 2025, "ALL", 250000)
    home = search_homes("LS1", "A", limit=1, exact_district=True)[0]
    address = (home["house"], home["unit"], home["street"])
    expected_matches = comparables(signature, home["postcode"], address, "A", 2025, 3)
    app = AppTest.from_file(ROOT / "dashboard.py", default_timeout=90).run()
    widget(app.sidebar.radio, "Analysis page").set_value("Budget explorer")
    app.run()
    widget(app.button, "Explore recorded sales").click()
    app.run()
    assert not app.exception and not app.error
    assert widget(app.metric, "Recorded residential sales").value == f"{expected['count']:,}"
    assert widget(app.metric, "Sales at or below budget").value == f"{expected['within_budget_count']:,}"
    assert any(frame.value.iloc[2]["Recorded price"] == pounds(expected["median_gbp"])
               for frame in app.dataframe if "Recorded price" in frame.value.columns)
    widget(app.sidebar.radio, "Analysis page").set_value("Local housing context")
    app.run()
    assert not app.exception and not app.error
    assert widget(app.metric, "ONS median purchase price").value != "Unavailable"
    widget(app.sidebar.radio, "Analysis page").set_value("Postcode exploration")
    app.run()
    widget(app.sidebar.radio, "Postcode view").set_value("Find a home")
    app.run()
    widget(app.sidebar.text_input, "Full or partial postcode").set_value(home["postcode"])
    app.run()
    widget(app.sidebar.selectbox, "House number or name").set_value(address)
    app.run()
    widget(app.button, "Find comparable sales").click()
    app.run()
    assert not app.exception and not app.error
    assert widget(app.metric, "Matching homes with recorded sales").value == f"{expected_matches['candidate_count']:,}"
    assert any(element.value == "Property size and energy performance" for element in app.subheader)
