"""Exercise dashboard calculations, release checks and Streamlit pages."""

from decimal import Decimal
from pathlib import Path
import csv
import json
import os
from time import perf_counter
from unittest.mock import MagicMock

import pytest
from streamlit.testing.v1 import AppTest

from src import dashboard_data as data
from src import postcode_analysis as postcode
from src.config import PROPERTY_2025, RAW_DIR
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


def test_database_configuration_error_keeps_safe_setup_instruction(monkeypatch):
    def fail():
        raise data.ConfigurationError("Set DASHBOARD_PGPASSWORD in the local .env.dashboard file.")

    monkeypatch.setattr(data, "connect_dashboard", fail)
    with pytest.raises(data.DashboardDataError, match="Set DASHBOARD_PGPASSWORD"):
        data.read_live()


@pytest.mark.parametrize("failure", [
    data.psycopg.errors.UndefinedTable, data.psycopg.errors.UndefinedFunction,
    data.psycopg.errors.InvalidSchemaName,
])
def test_missing_analytical_objects_explain_restore_without_sql_details(monkeypatch, failure):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.side_effect = failure("private SQL object details")
    monkeypatch.setattr(data, "connect_dashboard", lambda: connection)
    with pytest.raises(data.DashboardDataError, match="missing its analytical release") as error:
        data.read_live()
    assert "Restore the matching team database backup" in str(error.value)
    assert "private SQL object details" not in str(error.value)


def test_live_release_reads_start_a_read_only_transaction(monkeypatch):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.return_value.fetchall.return_value = [(2025, 0, "source", "hash")]
    connection.execute.return_value.fetchone.return_value = ("reference",)
    monkeypatch.setattr(data, "connect_dashboard", lambda: connection)
    monkeypatch.setattr(data, "verify_target", lambda connection: None)
    monkeypatch.setattr(data, "execute_report", lambda connection, name: {"rows": [annual(2025, "100", 42)]})
    assert data.read_live()["national"][0]["transaction_count"] == 42
    statements = [call.args[0].strip() for call in connection.execute.call_args_list]
    assert statements[0] == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
    assert all(statement.startswith(("SELECT ", "SET ")) for statement in statements)


@pytest.fixture
def runtime_release(tmp_path, monkeypatch):
    report = tmp_path / "data/historical/business_analysis/national.json"
    release = report.with_name("dashboard_release.json")
    report.parent.mkdir(parents=True)
    live = {"national": [annual(2025, "100", 42)]}
    report.write_text(json.dumps({"rows": live["national"]}))
    metadata = {
        "signature": data.live_signature(live), "files": {"national": data.digest(report.read_bytes())},
        "published_at": "2026-12-10T15:00:00+00:00",
        "computed_at": {"national": "2026-12-10T14:00:00+00:00"},
    }
    release.write_text(json.dumps(metadata))
    monkeypatch.setattr(data, "ROOT", tmp_path)
    monkeypatch.setattr(data, "RELEASE", release)
    monkeypatch.setattr(data, "evidence_paths", lambda: {"national": report})
    monkeypatch.setattr(data, "read_live", lambda: live)
    return report, release, live, metadata


def test_release_checks_local_contents_and_live_signature(runtime_release):
    report, _, live, _ = runtime_release
    assert data.load_release()[2] == {"national": {"rows": live["national"]}}
    report.write_bytes(b'{"rows": []}')
    with pytest.raises(data.DashboardDataError, match="exports changed"):
        data.load_release()
    live["national"][0]["transaction_count"] += 1
    with pytest.raises(data.DashboardDataError, match="cache changed"):
        data.load_release()


def test_missing_package_lists_relative_files_and_recovery(runtime_release):
    report, release, _, _ = runtime_release
    report.unlink()
    release.unlink()
    with pytest.raises(data.DashboardDataError, match="Missing dashboard files") as error:
        data.load_release()
    message = str(error.value)
    assert "data/historical/business_analysis/national.json" in message
    assert "data/historical/business_analysis/dashboard_release.json" in message
    assert "matching database and pinned evidence package" in message
    assert "--publish-existing" not in message
    assert str(report.parent.parent.parent.parent) not in message


def test_missing_registration_explains_explicit_publish(runtime_release):
    _, release, _, _ = runtime_release
    release.unlink()
    with pytest.raises(data.DashboardDataError, match="registration is missing") as error:
        data.load_release()
    assert "python -m src.dashboard_data --publish-existing" in str(error.value)


def test_unreadable_evidence_is_a_setup_error(runtime_release):
    report, _, _, _ = runtime_release
    report.unlink()
    report.mkdir()
    with pytest.raises(data.DashboardDataError, match="Unreadable dashboard files") as error:
        data.load_release()
    assert "data/historical/business_analysis/national.json" in str(error.value)


@pytest.mark.parametrize("metadata", [
    None, [], {}, {"files": []},
    {"signature": "bad", "files": {"national": "0" * 64},
     "computed_at": {"national": "2026-12-10T14:00:00+00:00"},
     "published_at": "2026-12-10T15:00:00+00:00"},
])
def test_malformed_registration_is_a_setup_error(runtime_release, metadata):
    _, release, _, _ = runtime_release
    release.write_text(json.dumps(metadata))
    with pytest.raises(data.DashboardDataError, match="registration is malformed"):
        data.load_release()


@pytest.mark.parametrize(("field", "value"), [
    ("files", []), ("files", {}), ("computed_at", []), ("computed_at", {}),
    ("computed_at", {"national": None}), ("published_at", "invalid"),
])
def test_invalid_registration_fields_are_rejected(runtime_release, field, value):
    _, release, _, metadata = runtime_release
    metadata[field] = value
    release.write_text(json.dumps(metadata))
    with pytest.raises(data.DashboardDataError, match="registration is malformed"):
        data.load_release()


def test_invalid_registration_json_is_a_setup_error(runtime_release):
    _, release, _, _ = runtime_release
    release.write_bytes(b"{")
    with pytest.raises(data.DashboardDataError, match="registration is malformed"):
        data.load_release()


@pytest.mark.parametrize("content", [b"{", b"null", b"[]", b'{"rows": {}}', b'{"rows": [1]}'])
def test_malformed_evidence_is_a_setup_error(runtime_release, content):
    report, release, _, metadata = runtime_release
    report.write_bytes(content)
    metadata["files"]["national"] = data.digest(content)
    release.write_text(json.dumps(metadata))
    with pytest.raises(data.DashboardDataError, match="evidence JSON is malformed") as error:
        data.load_release()
    assert "data/historical/business_analysis/national.json" in str(error.value)


@pytest.mark.parametrize(("name", "value"), [
    ("profile", {"years": [], "payloads": {}}),
    ("profile", {"years": {}, "payloads": None}),
    ("audit", {"coverage": None}),
    ("audit", {"coverage": {"rows": [None]}}),
])
def test_malformed_profile_and_audit_are_setup_errors(name, value):
    with pytest.raises(data.DashboardDataError, match="evidence JSON is malformed"):
        data.decode_evidence({name: json.dumps(value).encode()})


def test_check_reports_missing_package_and_database_configuration(runtime_release, monkeypatch, capsys):
    report, release, _, _ = runtime_release
    report.unlink()
    release.unlink()

    def unavailable():
        raise data.DashboardDataError("Set DASHBOARD_PGPASSWORD in the local .env.dashboard file.")

    monkeypatch.setattr(data, "read_live", unavailable)
    assert data.main(["--check"]) == 1
    output = capsys.readouterr().err
    assert "national.json" in output
    assert "dashboard_release.json" in output
    assert "Set DASHBOARD_PGPASSWORD" in output


def test_check_is_read_only_and_needs_no_original_inputs(runtime_release, monkeypatch, capsys):
    report, release, _, _ = runtime_release
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in (report, release)}

    def forbidden(*args, **kwargs):
        pytest.fail("A setup check must not publish a release or read its original input plan")

    monkeypatch.setattr(data, "publish_existing", forbidden)
    monkeypatch.setattr(data, "write_json", forbidden)
    monkeypatch.setattr(data, "selected_inputs", forbidden)
    monkeypatch.setattr(data, "PLAN", report.parent / "absent-selection.json")
    assert data.main(["--check"]) == 0
    assert "check passed" in capsys.readouterr().out
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in before} == before


def test_check_and_publish_are_mutually_exclusive(capsys):
    with pytest.raises(SystemExit) as error:
        data.main(["--check", "--publish-existing"])
    assert error.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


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


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the full dashboard release and original 2025 source CSV")
def test_live_market_map_quarterly_sales_and_home_lookup():
    """Exercise optional database functions and the address-selection view."""
    with (RAW_DIR / PROPERTY_2025.path).open(encoding="utf-8-sig", newline="") as stream:
        source_row = next(csv.reader(stream, strict=True))
    source_postcode = source_row[3]
    source_address = tuple(source_row[index].strip().upper() for index in (7, 8, 9))
    assert source_postcode.strip()
    app = AppTest.from_file(ROOT / "dashboard.py", default_timeout=90)

    def widget(elements, label):
        return next(element for element in elements if element.label == label)

    def run():
        app.run()
        assert not app.exception and not app.error and not app.warning

    run()
    widget(app.sidebar.radio, "Analysis page").set_value("Housing market map")
    run()
    assert any(metric.label == "Most expensive full postcode" and metric.value != "Unavailable"
               for metric in app.metric)
    assert not any("To enable" in message.value for message in app.info)
    widget(app.selectbox, "Sales period").set_value("Q1")
    run()
    assert any(metric.label == "Most sales" for metric in app.metric)
    assert any("Q1 " in caption.value for caption in app.caption)

    widget(app.sidebar.radio, "Analysis page").set_value("Postcode exploration")
    run()
    widget(app.sidebar.radio, "Reporting population").set_value("ALL")
    widget(app.sidebar.radio, "Postcode view").set_value("Find a home")
    run()
    widget(app.sidebar.text_input, "Full postcode").set_value(source_postcode)
    run()
    address = widget(app.sidebar.selectbox, "House number or name")
    assert address.format_func(source_address) in address.options
    # AppTest.select_index uses display labels; this widget's values are address tuples.
    address.set_value(source_address)
    run()
    assert any(metric.label == "Last recorded sale" for metric in app.metric)
