"""Exercise buyer controls with tiny, inspectable results instead of a database.

These tests submit real Streamlit forms, inspect displayed values and change
population/home context. They protect the distinction between submitted filters
and previous results, which is easy to lose when Streamlit reruns the page.
"""

from copy import deepcopy
from datetime import date
from decimal import Decimal

import pytest
from streamlit.testing.v1 import AppTest

from src import buyer_tools
from src.dashboard_data import DashboardDataError

BUDGET_APP = """
import streamlit as st
from src.buyer_tools_view import show_budget
population = st.sidebar.radio("Test population", ("A", "ALL"))
show_budget("fixture-release", population)
"""
COMPARABLES_APP = """
import streamlit as st
from src.buyer_tools_view import show_comparables
population = st.sidebar.radio("Test population", ("A", "ALL"))
unit = st.sidebar.selectbox("Test selected flat", ("FLAT 1", "FLAT 2"))
show_comparables("fixture-release", population, "LS11AA", ("1", unit, "A STREET"))
"""


def widget(elements, label):
    """Find controls by their public labels so tests survive layout changes."""
    return next(element for element in elements if element.label == label)


def budget_result():
    """Make group totals reconcile while retaining an unknown and small cohort."""
    return {
        "scope_label": "LS1", "count": 100,
        "within_budget_count": 60, "within_budget_pct": Decimal("60"),
        "min_gbp": 50000, "q1_gbp": Decimal("125000"), "median_gbp": Decimal("200000"),
        "q3_gbp": Decimal("300000"), "max_gbp": 900000,
        "first_sale_date": date(2024, 1, 2), "last_sale_date": date(2025, 12, 1),
        "by_year": [
            {"sale_year": 2024, "count": 40, "within_budget_count": 30, "median_gbp": 180000},
            {"sale_year": 2025, "count": 60, "within_budget_count": 30, "median_gbp": 230000},
        ],
        "comparisons": [
            {"dimension": "new_build", "group_key": "Y", "count": 20, "within_budget_count": 5, "median_gbp": 350000},
            {"dimension": "new_build", "group_key": "N", "count": 75, "within_budget_count": 52, "median_gbp": 190000},
            {"dimension": "new_build", "group_key": "UNKNOWN", "count": 5, "within_budget_count": 3, "median_gbp": 220000},
            {"dimension": "tenure", "group_key": "F", "count": 40, "within_budget_count": 30, "median_gbp": 180000},
            {"dimension": "tenure", "group_key": "L", "count": 60, "within_budget_count": 30, "median_gbp": 260000},
        ],
    }


@pytest.fixture
def budget_app(monkeypatch):
    """Capture submitted filters and allow each test to change the returned cohort."""
    calls = []
    state = {"result": budget_result(), "error": None}

    def summary(*arguments):
        """Return a fresh result so display code cannot accidentally change the fixture."""
        calls.append(arguments)
        if state["error"]:
            raise DashboardDataError(state["error"])
        return deepcopy(state["result"])

    monkeypatch.setattr(buyer_tools, "budget_summary", summary)
    app = AppTest.from_string(BUDGET_APP).run()
    assert not app.exception
    return app, calls, state


def test_budget_form_queries_only_on_submit_and_forwards_exact_filters(budget_app):
    """Avoid a database query on first open and preserve the visitor's explicit scope."""
    app, calls, _ = budget_app
    assert not calls and not app.metric
    widget(app.selectbox, "Budget postcode scope").set_value("sector")
    widget(app.text_input, "Budget postcode").set_value("LS1 1")
    widget(app.selectbox, "Budget property type").set_value("F")
    widget(app.slider, "Budget sale years").set_value((2020, 2024))
    widget(app.number_input, "Maximum purchase budget (£)").set_value(200000)
    widget(app.button, "Explore recorded sales").click().run()
    assert not app.exception and not app.error
    assert calls == [("fixture-release", "sector", "LS1 1", "A", 2020, 2024, "F", 200000)]
    assert widget(app.metric, "Recorded residential sales").value == "100"
    assert widget(app.metric, "Sales at or below budget").value == "60"
    assert widget(app.metric, "Share at or below budget").value == "60.00%"
    assert any("2020–2024" in caption.value and "£200,000.00" in caption.value for caption in app.caption)


def test_budget_price_ranges_and_classification_groups_keep_evidence(budget_app):
    """Retain exact quartiles, unknown groups and low-volume labels in visible tables."""
    app, _, _ = budget_app
    widget(app.button, "Explore recorded sales").click().run()
    prices, annual, new_build, tenure = [element.value for element in app.dataframe]
    assert prices["Recorded price"].tolist() == ["£50,000.00", "£125,000.00", "£200,000.00", "£300,000.00", "£900,000.00"]
    assert annual["Recorded sales"].tolist() == [40, 60]
    assert annual["Share at or below budget"].tolist() == ["75.00%", "50.00%"]
    assert new_build["Group"].tolist() == ["New build", "Existing home", "Unknown new-build status"]
    assert new_build["Evidence"].tolist() == ["Low volume", "30 or more sales", "Low volume"]
    assert tenure["Group"].tolist() == ["Freehold", "Leasehold"]
    assert tenure["Recorded sales"].dtype.kind in "iu"
    assert any("size and condition can differ" in caption.value.lower() for caption in app.caption)


def test_budget_population_change_hides_previous_results_until_new_submit(budget_app):
    """Never label Category A figures as the newly selected combined population."""
    app, calls, _ = budget_app
    widget(app.button, "Explore recorded sales").click().run()
    widget(app.sidebar.radio, "Test population").set_value("ALL").run()
    assert len(calls) == 1 and not app.metric and not app.dataframe
    widget(app.button, "Explore recorded sales").click().run()
    assert len(calls) == 2 and calls[-1][3] == "ALL"
    assert widget(app.metric, "Recorded residential sales").value == "100"


def test_budget_invalid_scope_and_query_failure_do_not_leave_old_figures(budget_app):
    """Clear a previous success before handling an invalid or failed new submission."""
    app, calls, state = budget_app
    widget(app.button, "Explore recorded sales").click().run()
    widget(app.text_input, "Budget postcode").set_value("LS")
    widget(app.button, "Explore recorded sales").click().run()
    assert len(calls) == 1 and app.warning and not app.metric
    state["error"] = "The buyer tools need local setup."
    widget(app.text_input, "Budget postcode").set_value("LS1")
    widget(app.button, "Explore recorded sales").click().run()
    assert len(calls) == 2 and not app.metric and not app.dataframe
    assert [message.value for message in app.error] == [state["error"]]


def test_empty_budget_cohort_has_no_invented_price_range(budget_app):
    """Zero matching sales leave percentages and price quartiles unavailable."""
    app, _, state = budget_app
    state["result"].update(count=0, within_budget_count=0, within_budget_pct=None,
                           q1_gbp=None, median_gbp=None, q3_gbp=None, min_gbp=None, max_gbp=None)
    widget(app.button, "Explore recorded sales").click().run()
    assert not app.exception and not app.dataframe
    assert widget(app.metric, "Recorded residential sales").value == "0"
    assert widget(app.metric, "Share at or below budget").value == "Unavailable"
    assert any("No eligible recorded sales" in message.value for message in app.info)


def comparable_result():
    """Include separate flats and a wider-district result to test identity and scope."""
    return {
        "subject_type": "F", "scope_label": "LS1",
        "start_year": 2023, "end_year": 2025, "candidate_count": 3,
        "rows": [
            {"postcode": "LS11AA", "house": "3", "unit": "FLAT 1", "street": "A STREET",
             "sale_date": date(2025, 5, 1), "price_gbp": 210000, "property_type": "F", "match_scope": "Same full postcode"},
            {"postcode": "LS11AA", "house": "3", "unit": "FLAT 2", "street": "A STREET",
             "sale_date": date(2024, 5, 1), "price_gbp": 220000, "property_type": "F", "match_scope": "Same full postcode"},
            {"postcode": "LS12AB", "house": "4", "unit": "", "street": "B STREET",
             "sale_date": date(2023, 5, 1), "price_gbp": 190000, "property_type": "F", "match_scope": "Same postcode district"},
        ],
    }


@pytest.fixture
def comparables_app(monkeypatch):
    """Capture one selected address and replace the expensive read with three rows."""
    calls = []
    state = {"result": comparable_result(), "error": None}

    def comparables(*arguments):
        """Expose errors through the same safe interface as the real reader."""
        calls.append(arguments)
        if state["error"]:
            raise DashboardDataError(state["error"])
        return deepcopy(state["result"])

    monkeypatch.setattr(buyer_tools, "comparables", comparables)
    app = AppTest.from_string(COMPARABLES_APP).run()
    assert not app.exception
    return app, calls, state


def test_comparable_sales_keep_flat_identity_dates_and_matching_scope(comparables_app):
    """Forward the complete subject identity and display the returned sale evidence."""
    app, calls, _ = comparables_app
    assert not calls and not app.dataframe
    widget(app.button, "Find comparable sales").click().run()
    assert calls == [("fixture-release", "LS11AA", ("1", "FLAT 1", "A STREET"), "A", 2025, 3)]
    frame = app.dataframe[0].value
    assert frame["Home"].tolist()[:2] == ["FLAT 1, 3, A STREET, LS1 1AA", "FLAT 2, 3, A STREET, LS1 1AA"]
    assert frame["Sale date"].tolist() == ["2025-05-01", "2024-05-01", "2023-05-01"]
    assert frame["Price paid"].tolist() == ["£210,000.00", "£220,000.00", "£190,000.00"]
    assert frame["Location match"].tolist()[-1] == "Same postcode district"
    assert widget(app.metric, "Matching homes with recorded sales").value == "3"


def test_comparable_home_population_and_time_controls_do_not_reuse_other_results(comparables_app):
    """A selected flat or population is part of the result identity, not just its label."""
    app, calls, _ = comparables_app
    widget(app.button, "Find comparable sales").click().run()
    widget(app.sidebar.selectbox, "Test selected flat").set_value("FLAT 2").run()
    assert len(calls) == 1 and not app.dataframe
    widget(app.sidebar.radio, "Test population").set_value("ALL").run()
    widget(app.selectbox, "Comparable sales through year").set_value(2024)
    widget(app.selectbox, "Look-back period (years)").set_value(5)
    widget(app.button, "Find comparable sales").click().run()
    assert calls[-1] == ("fixture-release", "LS11AA", ("1", "FLAT 2", "A STREET"), "ALL", 2024, 5)


@pytest.mark.parametrize("problem", ["empty", "ambiguous", "error"])
def test_comparable_empty_type_ambiguity_and_reader_errors_have_clear_messages(problem, comparables_app):
    """Missing matches and missing setup must not masquerade as valid comparison tables."""
    app, _, state = comparables_app
    if problem == "error":
        state["error"] = "The comparable-sales query is unavailable."
    else:
        state["result"].update(candidate_count=0, rows=[])
        if problem == "ambiguous":
            state["result"]["subject_type"] = None
    widget(app.button, "Find comparable sales").click().run()
    assert not app.exception and not app.dataframe
    if problem == "error":
        assert [message.value for message in app.error] == [state["error"]]
    elif problem == "ambiguous":
        assert not app.metric and any("unambiguous" in message.value for message in app.info)
    else:
        assert widget(app.metric, "Matching homes with recorded sales").value == "0"
        assert any("No other homes match" in message.value for message in app.info)
