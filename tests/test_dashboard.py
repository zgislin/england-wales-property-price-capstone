"""Protect dashboard calculations, release identity and real user journeys.

Small fixtures make expected values easy to inspect without a database. Tests
marked with CAPSTONE_TEST_DASHBOARD use the prepared local release and its reader
login, so they also check the SQL-backed controls that mocks cannot verify.
"""

from decimal import Decimal
from pathlib import Path
import csv
from datetime import date
import json
import os
from time import perf_counter
from unittest.mock import MagicMock

import pytest
from streamlit.testing.v1 import AppTest

from src import dashboard_data as data
from src import postcode_analysis as postcode
from src import property_sales
from src.config import PROPERTY_2025, RAW_DIR
from src.dashboard_charts import annual_rows, compare, pounds, price_points, trend

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("National overview", "Regions and countries", "Property types",
         "Postcode exploration", "Top 10 rankings", "Data quality and methodology")


def annual(year, price, count, *, population="A", key="R"):
    """Make a small observation with equal price bases so filtering and comparison rules are easy to see."""
    return {"sale_year": year, "median_real_gbp": price, "median_nominal_gbp": price,
            "transaction_count": count, "population": population, "group_key": key, "group_name": key}


def test_population_years_and_chart_preparation():
    """Keep reporting populations separate and reject unsupported periods before drawing a chart."""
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
    """Retain incomplete groups for inspection while preventing weak comparisons from becoming ranked results."""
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
    """Avoid implying a complete annual history when an export contains only endpoint observations."""
    points = price_points([annual(1995, "100", 42), annual(2025, "150", 60)], ("real",))
    figure = trend(points, endpoints=True)
    assert figure.data[0].mode == "markers"
    assert list(figure.layout.xaxis.tickvals) == [1995, 2025]
    assert "sales" in figure.data[0].hovertemplate
    assert trend(points).data[0].mode == "lines+markers"


def test_postcode_search_normalization_and_missing_years():
    """Normalise user spelling and leave growth unavailable across an unobserved year."""
    assert postcode.normalize(" lS1 \t 1 ") == "LS11"
    rows = [annual(1995, "100", 42), annual(1997, "150", 4), annual(1998, "165", 12)]
    selected, missing = postcode.observations(rows, 1995, 1998)
    assert missing == [1996]
    assert [row["sale_year"] for row in selected] == [1995, 1997, 1998]
    assert [row["real_yoy_pct"] for row in selected] == [None, None, Decimal("10.0000")]


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the approved local database and annual postcode release")
def test_live_postcode_options_and_reporting():
    """Verify real hierarchy queries and reject postcode aggregates registered for another release."""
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
    """Hide private driver diagnostics while giving the visitor an actionable connection message."""
    def fail():
        """Supply a controlled failure so the test can inspect the safe public message."""
        raise data.psycopg.OperationalError("private failure detail")

    monkeypatch.setattr(data, "connect_dashboard", fail)
    with pytest.raises(data.DashboardDataError, match="local configuration") as error:
        data.read_live()
    assert "private failure detail" not in str(error.value)


def test_database_configuration_error_keeps_safe_setup_instruction(monkeypatch):
    """Keep our own safe configuration hint so a missing secret can be fixed locally."""
    def fail():
        """Supply a controlled failure so the test can inspect the safe public message."""
        raise data.ConfigurationError("Set DASHBOARD_PGPASSWORD in the local .env.dashboard file.")

    monkeypatch.setattr(data, "connect_dashboard", fail)
    with pytest.raises(data.DashboardDataError, match="Set DASHBOARD_PGPASSWORD"):
        data.read_live()


@pytest.mark.parametrize("failure", [
    data.psycopg.errors.UndefinedTable, data.psycopg.errors.UndefinedFunction,
    data.psycopg.errors.InvalidSchemaName,
])
def test_missing_analytical_objects_explain_restore_without_sql_details(monkeypatch, failure):
    """Distinguish an absent analytical release from a connection failure without exposing raw SQL details."""
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.side_effect = failure("private SQL object details")
    monkeypatch.setattr(data, "connect_dashboard", lambda: connection)
    with pytest.raises(data.DashboardDataError, match="missing its analytical release") as error:
        data.read_live()
    assert "Restore the matching team database backup" in str(error.value)
    assert "private SQL object details" not in str(error.value)


def test_live_release_reads_start_a_read_only_transaction(monkeypatch):
    """Require every interactive release read to opt into one consistent read-only snapshot."""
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
    """Isolate file-identity tests with a tiny report and registration instead of needing the full dataset."""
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
    """Reject changed report bytes or live totals even when the old registration still exists."""
    report, _, live, _ = runtime_release
    assert data.load_release()[2] == {"national": {"rows": live["national"]}}
    report.write_bytes(b'{"rows": []}')
    with pytest.raises(data.DashboardDataError, match="exports changed"):
        data.load_release()
    live["national"][0]["transaction_count"] += 1
    with pytest.raises(data.DashboardDataError, match="cache changed"):
        data.load_release()


def test_missing_package_lists_relative_files_and_recovery(runtime_release):
    """Explain missing evidence without leaking a machine path or suggesting publication can create data."""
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
    """Offer registration only when the compact evidence itself is already present."""
    _, release, _, _ = runtime_release
    release.unlink()
    with pytest.raises(data.DashboardDataError, match="registration is missing") as error:
        data.load_release()
    assert "python -m src.dashboard_data --publish-existing" in str(error.value)


def test_unreadable_evidence_is_a_setup_error(runtime_release):
    """Turn an inaccessible report path into a useful setup message rather than an application traceback."""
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
    """Reject invalid registration containers before a page tries to read their metadata."""
    _, release, _, _ = runtime_release
    release.write_text(json.dumps(metadata))
    with pytest.raises(data.DashboardDataError, match="registration is malformed"):
        data.load_release()


@pytest.mark.parametrize(("field", "value"), [
    ("files", []), ("files", {}), ("computed_at", []), ("computed_at", {}),
    ("computed_at", {"national": None}), ("published_at", "invalid"),
])
def test_invalid_registration_fields_are_rejected(runtime_release, field, value):
    """Require a complete checksum and timestamp inventory so malformed metadata cannot look verified."""
    _, release, _, metadata = runtime_release
    metadata[field] = value
    release.write_text(json.dumps(metadata))
    with pytest.raises(data.DashboardDataError, match="registration is malformed"):
        data.load_release()


def test_invalid_registration_json_is_a_setup_error(runtime_release):
    """Report broken registration JSON through the same safe setup-error interface."""
    _, release, _, _ = runtime_release
    release.write_bytes(b"{")
    with pytest.raises(data.DashboardDataError, match="registration is malformed"):
        data.load_release()


@pytest.mark.parametrize("content", [b"{", b"null", b"[]", b'{"rows": {}}', b'{"rows": [1]}'])
def test_malformed_evidence_is_a_setup_error(runtime_release, content):
    """Check report structure as well as its checksum before the UI accesses report fields."""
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
    """Reject invalid supporting evidence before methodology cards consume its counts."""
    with pytest.raises(data.DashboardDataError, match="evidence JSON is malformed"):
        data.decode_evidence({name: json.dumps(value).encode()})


def test_check_reports_missing_package_and_database_configuration(runtime_release, monkeypatch, capsys):
    """Reveal independent file and database prerequisites in one diagnostic run."""
    report, release, _, _ = runtime_release
    report.unlink()
    release.unlink()

    def unavailable():
        """Supply a setup failure without relying on PostgreSQL actually being unavailable."""
        raise data.DashboardDataError("Set DASHBOARD_PGPASSWORD in the local .env.dashboard file.")

    monkeypatch.setattr(data, "read_live", unavailable)
    assert data.main(["--check"]) == 1
    output = capsys.readouterr().err
    assert "national.json" in output
    assert "dashboard_release.json" in output
    assert "Set DASHBOARD_PGPASSWORD" in output


def test_check_is_read_only_and_needs_no_original_inputs(runtime_release, monkeypatch, capsys):
    """Prove a setup check neither writes files nor requires the large original inputs of a valid release."""
    report, release, _, _ = runtime_release
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in (report, release)}

    def forbidden(*args, **kwargs):
        """Fail if the read-only check attempts publication or original-input planning."""
        pytest.fail("A setup check must not publish a release or read its original input plan")

    monkeypatch.setattr(data, "publish_existing", forbidden)
    monkeypatch.setattr(data, "write_json", forbidden)
    monkeypatch.setattr(data, "selected_inputs", forbidden)
    monkeypatch.setattr(data, "PLAN", report.parent / "absent-selection.json")
    assert data.main(["--check"]) == 0
    assert "check passed" in capsys.readouterr().out
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in before} == before


def test_check_and_publish_are_mutually_exclusive(capsys):
    """Prevent one invocation from confusing read-only inspection with release publication."""
    with pytest.raises(SystemExit) as error:
        data.main(["--check", "--publish-existing"])
    assert error.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


def test_cache_keys_on_file_contents():
    """Invalidate changed bytes and prevent one caller from mutating another cached result."""
    data.decode_evidence.clear()
    value = data.decode_evidence({"r": b'{"rows": [1]}'})
    value["r"]["rows"].append(2)
    assert data.decode_evidence({"r": b'{"rows": [1]}'}) == {"r": {"rows": [1]}}
    assert data.decode_evidence({"r": b'{"rows": [2]}'}) == {"r": {"rows": [2]}}


def test_ui_connection_error(monkeypatch):
    """Keep an unavailable release readable in the app instead of surfacing a traceback."""
    def unavailable():
        """Supply a setup failure without relying on PostgreSQL actually being unavailable."""
        raise data.DashboardDataError("Check the local database configuration.")

    monkeypatch.setattr(data, "load_release", unavailable)
    app = AppTest.from_file(ROOT / "dashboard.py").run()
    assert not app.exception
    assert app.error[0].value == "Check the local database configuration."


@pytest.fixture
def rankings_fixture(monkeypatch):
    """Use distinct cohorts and two flats so a small UI test can detect mixed populations or hidden units."""
    from src import property_rankings as rankings

    home = {"postcode": "LS11AA", "house": "22", "unit": "FLAT 1", "street": "HIGH STREET"}
    second_home = {**home, "unit": "FLAT 2"}
    category_a = {
        "most_traded_homes": [{**home, "sale_count": 12}, {**second_home, "sale_count": 11}],
        "busiest_full_postcodes": [{"postcode": "LS11AA", "sale_count": 50},
                                   {"postcode": "LS12BB", "sale_count": 49}],
        "largest_price_increases": [
            {**home, "first_sale_date": "1995-01-02", "first_price_gbp": 100000,
             "last_sale_date": "2025-02-03", "last_price_gbp": 250000,
             "price_increase_gbp": 150000, "price_increase_pct": 150.0},
            {**second_home, "first_sale_date": "1996-01-02", "first_price_gbp": 10000,
             "last_sale_date": "2024-02-03", "last_price_gbp": 110000,
             "price_increase_gbp": 100000, "price_increase_pct": 1000.0},
        ],
        "most_expensive_homes": [
            {**home, "sale_date": "2020-02-03", "price_gbp": 9000000},
            {**second_home, "sale_date": "2021-02-03", "price_gbp": 8000000},
        ],
    }
    combined_home = {"postcode": "CF101AA", "house": "8", "unit": "", "street": "CASTLE STREET"}
    combined = {
        "most_traded_homes": [{**combined_home, "sale_count": 19}],
        "busiest_full_postcodes": [{"postcode": "CF101AA", "sale_count": 75}],
        "largest_price_increases": [
            {**combined_home, "first_sale_date": "1997-03-04", "first_price_gbp": 200000,
             "last_sale_date": "2023-04-05", "last_price_gbp": 600000,
             "price_increase_gbp": 400000, "price_increase_pct": 200.0},
        ],
        "most_expensive_homes": [
            {**combined_home, "sale_date": "2022-05-06", "price_gbp": 12000000},
        ],
    }
    calls = []

    def load(signature, population):
        """Record the requested cohort while avoiding database or local-release prerequisites."""
        assert signature == "fixture-release"
        calls.append(population)
        return {"A": category_a, "ALL": combined}[population]

    monkeypatch.setattr(rankings, "load_rankings", load)
    app = AppTest.from_string("""
import streamlit as st
from src.rankings_view import show_rankings
population = st.sidebar.radio("Reporting population", ["A", "ALL"])
show_rankings("fixture-release", population)
""")
    return app, calls


def test_rankings_view_preserves_recorded_values_and_population(rankings_fixture):
    """Keep full addresses, pound-ranked gains and native sale counts visible when the visitor changes cohort."""
    app, calls = rankings_fixture
    app.run()
    assert not app.exception and not app.error
    assert [heading.value for heading in app.subheader] == [
        "Most-traded homes", "Busiest full postcodes", "Largest positive price increases", "Most-expensive homes",
    ]
    assert len(app.dataframe) == 4
    charts = [json.loads(element.proto.spec) for element in app.get("plotly_chart")]
    assert len(charts) == 4
    assert [chart["data"][0]["x"] for chart in charts] == [
        [12, 11], [50, 49], [150000, 100000], [9000000, 8000000],
    ]
    assert all(chart["layout"]["yaxis"]["autorange"] == "reversed" for chart in charts)
    assert "FLAT 1" in charts[0]["data"][0]["customdata"][0]
    assert "1995-01-02" in charts[2]["data"][0]["customdata"][0]
    assert [tab.label for tab in app.tabs] == ["Home sales", "Postcodes", "Price increases", "Highest prices"]
    assert any(metric.value == "£150.00k" for metric in app.metric)
    traded, busy, increases, expensive = [element.value for element in app.dataframe]
    assert traded["Home"].tolist() == ["FLAT 1, 22, HIGH STREET, LS1 1AA", "FLAT 2, 22, HIGH STREET, LS1 1AA"]
    assert traded["Recorded sales"].tolist() == [12, 11]
    assert traded["Recorded sales"].dtype.kind in "iu"
    assert busy["Full postcode"].tolist() == ["LS1 1AA", "LS1 2BB"]
    assert busy["Recorded sales"].tolist() == [50, 49]
    assert increases["Increase (£)"].tolist() == ["£150,000.00", "£100,000.00"]
    assert increases["Increase (%)"].tolist() == ["150.00%", "1,000.00%"]
    assert increases["Earliest sale date"].tolist() == ["1995-01-02", "1996-01-02"]
    assert increases["Latest sale date"].tolist() == ["2025-02-03", "2024-02-03"]
    assert expensive["Highest recorded price"].tolist() == ["£9,000,000.00", "£8,000,000.00"]
    assert expensive["Sale date"].tolist() == ["2020-02-03", "2021-02-03"]

    app.sidebar.radio[0].set_value("ALL").run()
    assert not app.exception and not app.error
    assert calls == ["A", "ALL"]
    charts = [json.loads(element.proto.spec) for element in app.get("plotly_chart")]
    assert [chart["data"][0]["x"] for chart in charts] == [[19], [75], [400000], [12000000]]
    assert len(app.dataframe) == 4 and all(len(element.value) == 1 for element in app.dataframe)
    assert app.dataframe[0].value["Home"].tolist() == ["8, CASTLE STREET, CF10 1AA"]
    assert app.dataframe[0].value["Recorded sales"].tolist() == [19]
    assert app.dataframe[1].value["Recorded sales"].tolist() == [75]
    assert app.dataframe[2].value["Increase (£)"].tolist() == ["£400,000.00"]
    assert app.dataframe[3].value["Highest recorded price"].tolist() == ["£12,000,000.00"]
    assert any("Categories A and B" in caption.value for caption in app.caption)


def test_rankings_view_reports_missing_cache_without_partial_tables(monkeypatch):
    """Explain the missing prepared results instead of rendering empty rankings that could look valid."""
    from src import property_rankings as rankings

    message = "The top-10 rankings cache is missing. Run python -m src.property_rankings --refresh."

    def unavailable(signature, population):
        """Supply a controlled setup failure so no actual cache or database is needed."""
        raise data.DashboardDataError(message)

    monkeypatch.setattr(rankings, "load_rankings", unavailable)
    app = AppTest.from_string("""
from src.rankings_view import show_rankings
show_rankings("fixture-release", "A")
""").run()
    assert not app.exception
    assert [error.value for error in app.error] == [message]
    assert not app.dataframe


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the approved local database and verified dashboard release")
def test_live_pages_and_filters():
    """Exercise the real release through navigation, cohort changes and empty or low-volume selections."""
    live, _, evidence = data.load_release()
    assert live["national"] == evidence["national"]["rows"]
    last = next(row for row in live["national"] if row["sale_year"] == 2025 and row["population"] == "A")
    app = AppTest.from_file(ROOT / "dashboard.py", default_timeout=15)

    def run(label):
        """Apply widget changes and fail if the rerun reports an application or setup error."""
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
        """Find controls by label so moving their layout does not change the intended test target."""
        return next(element for element in elements if element.label == label)

    def run():
        """Apply widget changes and fail if the rerun reports an application or setup error."""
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
    widget(app.sidebar.text_input, "Full or partial postcode").set_value(source_postcode)
    run()
    address = widget(app.sidebar.selectbox, "House number or name")
    assert address.format_func(source_address) in address.options
    # AppTest.select_index uses display labels; this widget's values are address tuples.
    address.set_value(source_address)
    run()
    assert any(metric.label == "Last recorded sale" for metric in app.metric)


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the approved local database and verified dashboard release")
def test_live_national_headlines_and_comparison_coverage():
    """Check headline values against the release and avoid unsupported group years."""
    live, _, evidence = data.load_release()
    national = sorted((row for row in live["national"] if row["population"] == "A"),
                      key=lambda row: row["sale_year"])
    first, latest = national[0], national[-1]
    expected_growth = (Decimal(latest["median_real_gbp"]) / Decimal(first["median_real_gbp"]) - 1) * 100
    _, audited_sales, matched_cpih, *_ = evidence["audit"]["coverage"]["rows"][0]
    expected_coverage = f"{Decimal(matched_cpih) / Decimal(audited_sales):.2%}"
    app = AppTest.from_file(ROOT / "dashboard.py", default_timeout=90).run()
    assert not app.exception and not app.error
    end = next(control for control in app.sidebar.selectbox if control.label == "End year")
    assert end.value == latest["sale_year"]
    headlines = {metric.label: metric.value for metric in app.metric}
    assert headlines["Real price growth"] == f"{expected_growth:,.2f}%"
    assert headlines["CPIH coverage"] == expected_coverage
    assert {"Historical property price trends", "Regional comparison", "Property types"} <= {
        heading.value for heading in app.subheader
    }
    charts = [json.loads(element.proto.spec) for element in app.get("plotly_chart")]
    assert len(charts[0]["data"]) == 2
    comparisons = [chart for chart in charts if chart["data"][0].get("orientation") == "h"]
    property_rows = [row for row in evidence["country_type"]["rows"]
                     if row["reporting_level"] == "property_type"]
    expected_groups = [{
        row["group_name"] for row in rows
        if row["sale_year"] == latest["sale_year"] and row["population"] == "A"
        and row["group_key"] is not None and row["group_name"]
        and row["median_real_gbp"] is not None and row["transaction_count"] >= data.LOW_VOLUME
    } for rows in (evidence["region"]["rows"], property_rows)]
    assert [set(chart["data"][0]["y"]) for chart in comparisons] == expected_groups

    next(control for control in app.sidebar.radio if control.label == "Reporting population").set_value("ALL")
    app.run()
    next(control for control in app.sidebar.selectbox if control.label == "End year").set_value(2010)
    app.run()
    assert not app.exception and not app.error
    assert sum("No published comparison is available for 2010" in message.value for message in app.info) == 2
    assert next(metric.value for metric in app.metric if metric.label == "CPIH coverage") == expected_coverage
    assert all(json.loads(element.proto.spec)["data"][0].get("orientation") != "h"
               for element in app.get("plotly_chart"))


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the approved release and installed home address search")
def test_live_partial_home_search_pagination_and_selected_postcode(monkeypatch):
    """Browse real prefix matches while keeping sale history scoped to one postcode."""
    search_calls, sale_calls, projection_keys = [], [], []
    real_search, real_sales, real_projection = (
        property_sales.search_homes, property_sales.sales, property_sales.project_price,
    )

    def search(*args, **kwargs):
        """Record prefix calls while retaining real SQL, so a broad input cannot silently query the database."""
        search_calls.append((args, kwargs))
        return real_search(*args, **kwargs)

    def sales(key, population):
        """Record full-postcode lookups to detect a selected home being mixed with other postcode histories."""
        rows = real_sales(key, population)
        sale_calls.append((key, population, rows))
        return rows

    def projection(signature, key, *args):
        """Check that the estimate uses the selected full postcode rather than the broader search prefix."""
        projection_keys.append(key)
        return real_projection(signature, key, *args)

    monkeypatch.setattr(property_sales, "search_homes", search)
    monkeypatch.setattr(property_sales, "sales", sales)
    monkeypatch.setattr(property_sales, "project_price", projection)
    app = AppTest.from_file(ROOT / "dashboard.py", default_timeout=90)

    def widget(elements, label):
        """Find controls by label so moving their layout does not change the intended test target."""
        return next(element for element in elements if element.label == label)

    def run():
        """Apply widget changes and fail if the rerun reports an application or setup error."""
        app.run()
        assert not app.exception and not app.error and not app.warning

    def identities():
        """Read complete home identities from the displayed page to detect duplicates and skipped boundaries."""
        frame = next(element.value for element in app.dataframe if "Postcode" in element.value.columns)
        assert len(frame) <= 50
        return [tuple((str(row["Postcode"]).replace(" ", ""), row["House number or name"],
                       row["Flat or unit"], row["Street"])) for _, row in frame.iterrows()]

    run()
    widget(app.sidebar.radio, "Analysis page").set_value("Postcode exploration")
    run()
    widget(app.sidebar.radio, "Reporting population").set_value("ALL")
    widget(app.sidebar.radio, "Postcode view").set_value("Find a home")
    run()
    widget(app.sidebar.text_input, "Full or partial postcode").set_value("LS")
    run()
    assert not search_calls and not sale_calls
    assert any("too broad" in message.value for message in app.info)

    widget(app.sidebar.text_input, "Full or partial postcode").set_value("ls1")
    run()
    first_page = identities()
    assert first_page and all(identity[0].startswith("LS1") for identity in first_page)
    assert search_calls[-1][1]["exact_district"] is False
    assert widget(app.button, "Previous homes").disabled
    assert not widget(app.button, "Next homes").disabled
    widget(app.button, "Next homes").click()
    run()
    second_page = identities()
    assert second_page and not set(first_page) & set(second_page)
    assert search_calls[-1][1]["after"] == first_page[-1]
    assert any("Page 2" in caption.value for caption in app.caption)
    assert len({identity[0] for identity in first_page + second_page}) > 1
    assert any(identity[0].startswith("LS10") for identity in first_page + second_page)
    widget(app.button, "Previous homes").click()
    run()
    assert identities() == first_page

    selected = first_page[0]
    button_label = ", ".join(part for part in (selected[2], selected[1], selected[3]) if part)
    button_label += f" · {selected[0][:-3]} {selected[0][-3:]}"
    widget(app.button, button_label).click()
    run()
    assert sale_calls and all(key == selected[0] for key, _, _ in sale_calls)
    assert projection_keys == [selected[0]]
    rows = sale_calls[-1][2]
    history = [row for row in rows if (row["house"], row["unit"], row["street"]) == selected[1:]]
    assert history
    assert widget(app.metric, "Last recorded sale").value == pounds(history[0]["price_gbp"])
    median = property_sales.latest_postcode_median(rows)
    assert widget(app.metric, "Latest postcode median").value == pounds(median["median_gbp"])
    assert widget(app.metric, "Supporting sales").value == f"{median['sale_count']:,}"
    latest_quarter_sales = sum(row["sale_date"].year == postcode.LAST_YEAR and row["sale_date"].month >= 10
                               for row in rows)
    assert widget(app.metric, f"Postcode sales · Q4 {postcode.LAST_YEAR}").value == f"{latest_quarter_sales:,}"
    displayed_history = next(element.value for element in app.dataframe
                             if list(element.value.columns) == ["Sale date", "Price paid"])
    assert displayed_history["Price paid"].tolist() == [pounds(row["price_gbp"]) for row in history]


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DASHBOARD") != "1",
                    reason="requires the approved release and prepared compact top-10 rankings cache")
def test_live_top_rankings_match_prepared_cache_and_switch_population(monkeypatch):
    """Check real cached results and both user-visible cohorts without rebuilding the full sales analysis."""
    from src import property_rankings as rankings
    from src.rankings_view import format_home, format_postcode

    signature = data.live_signature(data.load_release()[0])

    def forbid_rebuild(*args, **kwargs):
        """Fail if reading the page tries to open the maintenance connection used to scan raw sales."""
        pytest.fail("Reading top-10 rankings must use the compact cache without rebuilding it")

    monkeypatch.setattr(rankings, "connect", forbid_rebuild)
    payload = json.loads(rankings.CACHE.read_bytes())
    assert payload["scope"]["first_year"] == 1995 and payload["scope"]["last_year"] == 2025
    assert payload["scope"]["property_types"] == ["D", "S", "T", "F"]
    assert payload["scope"]["populations"] == ["A", "ALL"]
    assert payload["scope"]["home_identity"] == ["postcode", "house", "unit", "street"]
    cached = {population: rankings.load_rankings(signature, population) for population in ("A", "ALL")}
    metrics = {
        "most_traded_homes": "sale_count", "busiest_full_postcodes": "sale_count",
        "largest_price_increases": "price_increase_gbp", "most_expensive_homes": "price_gbp",
    }

    def identity(row):
        """Treat a recorded flat as a separate home when checking uniqueness and tied-rank order."""
        return tuple(row[field] for field in ("postcode", "house", "unit", "street"))

    for population, tables in cached.items():
        assert set(tables) == set(metrics)
        statistics = payload["statistics"][population]
        expected_sizes = {
            "most_traded_homes": statistics["home_count"],
            "busiest_full_postcodes": statistics["full_postcode_count"],
            "largest_price_increases": statistics["positive_increase_home_count"],
            "most_expensive_homes": statistics["home_count"],
        }
        for name, measure in metrics.items():
            rows = tables[name]
            assert 0 < len(rows) == min(10, expected_sizes[name]) <= 10
            assert all(isinstance(row[measure], int) and row[measure] > 0 for row in rows)
            if name == "busiest_full_postcodes":
                assert len({row["postcode"] for row in rows}) == len(rows)
                assert rows == sorted(rows, key=lambda row: (-row[measure], row["postcode"]))
            else:
                assert len({identity(row) for row in rows}) == len(rows)
                assert all(row["house"].strip() for row in rows)
                assert rows == sorted(rows, key=lambda row: (-row[measure], *identity(row)))
            assert all(row["postcode"].strip() and len(row["postcode"].replace(" ", "")) >= 5
                       for row in rows)
        for row in tables["largest_price_increases"]:
            first, latest = date.fromisoformat(row["first_sale_date"]), date.fromisoformat(row["last_sale_date"])
            assert date(1995, 1, 1) <= first < latest <= date(2025, 12, 31)
            assert row["price_increase_gbp"] == row["last_price_gbp"] - row["first_price_gbp"] > 0
            expected_percentage = row["price_increase_gbp"] / row["first_price_gbp"] * 100
            assert row["price_increase_pct"] == pytest.approx(expected_percentage, rel=0, abs=0.0001)
        assert all(date(1995, 1, 1) <= date.fromisoformat(row["sale_date"]) <= date(2025, 12, 31)
                   for row in tables["most_expensive_homes"])

    app = AppTest.from_file(ROOT / "dashboard.py", default_timeout=90).run()
    next(control for control in app.sidebar.radio if control.label == "Analysis page").set_value("Top 10 rankings")

    def check_display(population):
        """Compare the displayed rows with the small release cache, including order and original numeric counts."""
        app.run()
        assert not app.exception and not app.error and not app.warning
        assert len(app.dataframe) == 4
        tables = cached[population]
        traded, busy, increases, expensive = [element.value for element in app.dataframe]
        for frame, name in zip((traded, busy, increases, expensive), metrics):
            assert len(frame) == len(tables[name]) <= 10
            assert frame["Rank"].tolist() == list(range(1, len(frame) + 1))
        assert traded["Home"].tolist() == [format_home(row) for row in tables["most_traded_homes"]]
        assert traded["Recorded sales"].tolist() == [row["sale_count"] for row in tables["most_traded_homes"]]
        assert traded["Recorded sales"].dtype.kind in "iu"
        assert busy["Full postcode"].tolist() == [format_postcode(row["postcode"])
                                                for row in tables["busiest_full_postcodes"]]
        assert busy["Recorded sales"].tolist() == [row["sale_count"] for row in tables["busiest_full_postcodes"]]
        assert increases["Home"].tolist() == [format_home(row) for row in tables["largest_price_increases"]]
        assert increases["Earliest sale date"].tolist() == [row["first_sale_date"] for row in tables["largest_price_increases"]]
        assert increases["Latest sale date"].tolist() == [row["last_sale_date"] for row in tables["largest_price_increases"]]
        assert increases["Increase (£)"].tolist() == [pounds(row["price_increase_gbp"])
                                                    for row in tables["largest_price_increases"]]
        assert expensive["Home"].tolist() == [format_home(row) for row in tables["most_expensive_homes"]]
        assert expensive["Sale date"].tolist() == [row["sale_date"] for row in tables["most_expensive_homes"]]
        assert expensive["Highest recorded price"].tolist() == [pounds(row["price_gbp"])
                                                               for row in tables["most_expensive_homes"]]

    check_display("A")
    next(control for control in app.sidebar.radio if control.label == "Reporting population").set_value("ALL")
    check_display("ALL")
    assert any("1995–2025" in caption.value and "Categories A and B" in caption.value
               for caption in app.caption)
