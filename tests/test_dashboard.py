"""Exercise dashboard calculations, release checks and Streamlit pages."""

from decimal import Decimal
from pathlib import Path
import json
import os
from time import perf_counter

import pytest
from streamlit.testing.v1 import AppTest

from src import dashboard_data as data
from src import postcode_analysis as postcode
from src.dashboard_charts import annual_rows, compare, pounds, price_points, trend

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("National overview", "Regions and countries", "Property types",
         "Postcode exploration", "Data quality and methodology")


def annual(year, price, count, *, population="A", key="R"):
    return {"sale_year": year, "median_real_gbp": price, "median_nominal_gbp": price,
            "transaction_count": count, "population": population, "group_key": key, "group_name": key}


def test_population_years_and_chart_preparation():
    rows = [annual(2025, "120.50", 40), annual(1995, "100", 60),
            annual(2025, "94", 100, population="ALL")]
    assert [row["transaction_count"] for row in annual_rows(rows, "ALL")] == [100]
    assert len(annual_rows(rows, "A", 1995, 2025)) == 2
    with pytest.raises(ValueError):
        annual_rows(rows, "ALL", 1995, 2025)
    with pytest.raises(ValueError):
        annual_rows(rows, "B")
    points = price_points(annual_rows(rows, "A"), ("real",))
    assert points["Year"].tolist() == [1995, 2025]
    assert points["Median price"].tolist() == [100, 120.5]
    assert price_points([], ("real",)).empty
    assert pounds(Decimal("1234.50")) == "£1,234.50"
    assert pounds(None) == "Unavailable"


def test_comparison_uses_actual_medians_and_flags_small_or_missing_endpoints():
    rows = [annual(1995, "100", 29), annual(2025, "120.50", 30),
            annual(2025, "110", 60, key="S"), annual(1995, "50", 200, key=None),
            annual(2025, "74", 200, key=None)]
    result = compare(rows, 1995, 2025, "real").set_index("Group")
    assert result.loc["R", "Change (%)"] == 20.5
    assert result.loc["R", "Change (£)"] == 20.5
    assert result.loc["R", "Comparison status"] == "Low volume"
    assert result.loc["S", "Comparison status"] == "Missing endpoint"
    assert result.loc["Unknown geography", "Comparison status"] == "Unknown geography"


def test_endpoint_charts_use_discrete_points_and_exact_years():
    points = price_points([annual(1995, "100", 42), annual(2025, "150", 60)], ("real",))
    figure = trend(points, endpoints=True)
    assert figure.data[0].mode == "markers"
    assert list(figure.layout.xaxis.tickvals) == [1995, 2025]
    assert "sales" in figure.data[0].hovertemplate
    assert trend(points).data[0].mode == "lines+markers"


def test_postcode_search_normalization_and_missing_years():
    assert postcode.normalize(" lS1 \t 1 ") == "LS11"
    rows = [annual(1995, "100", 42), annual(1997, "150", 4), annual(1998, "165", 12)]
    selected, missing = postcode.observations(rows, 1995, 1998)
    assert missing == [1996]
    assert [row["sale_year"] for row in selected] == [1995, 1997, 1998]
    assert [row["real_yoy_pct"] for row in selected] == [None, None, Decimal("10.0000")]


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the approved local database and annual postcode release")
def test_live_postcode_options_and_reporting():
    signature = data.live_signature(data.load_release()[0])
    areas = {row["area"] for row in postcode.options(signature, "area")}
    assert {"LS", "CF", "CV"} <= areas
    assert {"LS1"} <= {row["district"] for row in postcode.options(signature, "district", "LS")}
    sectors = postcode.options(signature, "sector", "LS", "LS1")
    assert sectors and all(row["sector"].startswith("LS1 ") for row in sectors)
    assert any(row["sector"] == "LS1 1" for row in postcode.find(signature, " ls1  1 "))
    assert postcode.find(signature, "ZZ99") == []
    for population in ("A", "ALL"):
        rows = postcode.annual(signature, "district", "LS", "LS1", "", population)
        assert rows and {row["population"] for row in rows} == {population}
        assert all(row["transaction_count"] > 0 for row in rows)
    with pytest.raises(data.DashboardDataError, match="different release"):
        postcode.options("invalid signature", "area")


def test_database_failure_is_actionable_and_does_not_expose_error(monkeypatch):
    def fail():
        raise data.psycopg.OperationalError("private failure detail")

    monkeypatch.setattr(data, "connect_dashboard", fail)
    with pytest.raises(data.DashboardDataError, match="local configuration") as error:
        data.read_live()
    assert "private failure detail" not in str(error.value)


def test_release_checks_local_contents_and_live_signature(tmp_path, monkeypatch):
    report = tmp_path / "report.json"
    release = tmp_path / "release.json"
    live = {"national": [annual(2025, "100", 42)]}
    report.write_bytes(b'{"rows": [1]}')
    release.write_text(json.dumps({
        "signature": data.live_signature(live), "files": {"report": data.digest(report.read_bytes())},
    }))
    monkeypatch.setattr(data, "RELEASE", release)
    monkeypatch.setattr(data, "evidence_paths", lambda: {"report": report})
    monkeypatch.setattr(data, "read_live", lambda: live)
    assert data.load_release()[2] == {"report": {"rows": [1]}}
    report.write_bytes(b'{"rows": [2]}')
    with pytest.raises(data.DashboardDataError, match="exports changed"):
        data.load_release()
    live["national"][0]["transaction_count"] += 1
    with pytest.raises(data.DashboardDataError, match="cache changed"):
        data.load_release()


def test_cache_keys_on_file_contents():
    data.decode_evidence.clear()
    value = data.decode_evidence({"r": b'{"rows": [1]}'})
    value["r"]["rows"].append(2)
    assert data.decode_evidence({"r": b'{"rows": [1]}'}) == {"r": {"rows": [1]}}
    assert data.decode_evidence({"r": b'{"rows": [2]}'}) == {"r": {"rows": [2]}}


def test_ui_connection_error(monkeypatch):
    def unavailable():
        raise data.DashboardDataError("Check the local database configuration.")

    monkeypatch.setattr(data, "load_release", unavailable)
    app = AppTest.from_file(ROOT / "dashboard.py").run()
    assert not app.exception
    assert app.error[0].value == "Check the local database configuration."


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the approved local database and verified dashboard release")
def test_live_pages_and_filters():
    live, _, evidence = data.load_release()
    assert live["national"] == evidence["national"]["rows"]
    last = next(row for row in live["national"] if row["sale_year"] == 2025 and row["population"] == "A")
    app = AppTest.from_file(ROOT / "dashboard.py", default_timeout=15)

    def run(label):
        started = perf_counter()
        app.run()
        print(f"{label}: {perf_counter() - started:.3f}s")
        assert not app.exception and not app.error

    data.decode_evidence.clear()
    run(PAGES[0])
    assert not app.exception and not app.error
    assert pounds(last["median_real_gbp"]) in [metric.value for metric in app.metric]
    app.sidebar.radio[1].set_value("ALL")
    run("National population change")
    for page in PAGES[1:]:
        app.sidebar.radio[0].set_value(page)
        run(page)
        if page == PAGES[1]:
            app.sidebar.button[0].click()
            run("Select all regions")
            assert set(app.multiselect[0].value) == set(app.multiselect[0].options)
            assert app.warning
            app.sidebar.button[1].click()
            run("Clear all regions")
            assert not app.multiselect[0].value
            assert any("Select at least one" in item.value for item in app.info)
            app.sidebar.radio[2].set_value("country")
            run("Country filter")
            assert any("Published endpoints only" in item.value for item in app.caption)
            app.multiselect[0].set_value([])
            run("Empty group filter")
            assert any("Select at least one" in item.value for item in app.info)
        elif page == PAGES[3]:
            app.sidebar.text_input[0].set_value(" ls1  1 ")
            run("Find LS1 sector")
            assert any("LS1 1" in item.value for item in app.caption)
            app.sidebar.text_input[0].set_value("CF10 1")
            run("Postcode low-volume sector")
            assert any("Fewer than" in item.value for item in app.warning)
            app.sidebar.text_input[0].set_value("ZZ99")
            run("Invalid postcode search")
            assert any("No observed" in item.value for item in app.warning)
