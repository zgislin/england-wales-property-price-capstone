"""Check local scope, exact distributions and honest comparable-home selection.

Offline checks validate input and bound query parameters. Opt-in SQL fixtures
replace permanent source references with session-local tables; they exercise the
real functions without inserting synthetic records into the historical release.
"""

import os
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from psycopg.rows import dict_row

from src import buyer_tools as buyers
from src.dashboard_data import DashboardDataError, live_signature, load_release
from src.database import ROOT, connect, connect_dashboard, verify_target

LIVE = pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DB") != "1", reason="requires local PostgreSQL")


@pytest.mark.parametrize(("level", "value", "expected"), [
    ("district", " ls1 ", "LS1"), ("district", "LS11", "LS11"),
    ("sector", " ls1 1 ", "LS11"), ("postcode", "ls1 1aa", "LS11AA"),
    ("district", "GIR", "GIR"), ("sector", "GIR 0", "GIR0"),
    ("postcode", "GIR 0AA", "GIR0AA"),
])
def test_explicit_scope_resolves_district_sector_ambiguity(level, value, expected):
    """The same compact LS11 key means different things at two explicit levels."""
    assert buyers.parse_scope(level, value) == expected
    assert buyers.scope_label("sector", "LS11") == "LS1 1"
    assert buyers.scope_label("postcode", "LS11AA") == "LS1 1AA"


@pytest.mark.parametrize(("level", "value"), [
    ("district", "LS"), ("district", "LS1 1AA"), ("sector", "LS1"),
    ("postcode", "LS1"), ("district", "LS1%"), ("district", "LS1' OR 1=1--"),
    ("postcode", None),
])
def test_bad_scope_never_opens_a_connection(level, value, monkeypatch):
    """Reject broad areas, SQL punctuation and wrong-level identifiers early."""
    connection = MagicMock()
    monkeypatch.setattr(buyers, "connect_dashboard", connection)
    with pytest.raises(ValueError, match="identifier"):
        buyers.budget_summary("release", level, value, "A", 2021, 2025, "ALL", 250000)
    connection.assert_not_called()


@pytest.mark.parametrize(("changes", "message"), [
    ({"start_year": 2026}, "years"), ({"end_year": 1994}, "years"),
    ({"start_year": True}, "years"), ({"population": "B"}, "Category"),
    ({"property_type": "O"}, "residential"), ({"budget": -1}, "budget"),
    ({"budget": True}, "budget"), ({"budget": 250000.5}, "budget"),
])
def test_budget_parameters_are_validated_before_query(changes, message, monkeypatch):
    """Invalid controls must not start a database query or silently change scope."""
    arguments = dict(signature="release", level="district", value="LS1", population="A",
                     start_year=2021, end_year=2025, property_type="ALL", budget=250000)
    arguments.update(changes)
    connection = MagicMock()
    monkeypatch.setattr(buyers, "connect_dashboard", connection)
    with pytest.raises(ValueError, match=message):
        buyers.budget_summary(**arguments)
    connection.assert_not_called()


def test_runtime_binds_values_and_rejects_stale_marker(monkeypatch):
    """Release verification and results share one read-only database snapshot."""
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.return_value.fetchone.return_value = ("release",)
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [{"count": 4, "within_budget_count": 3}]
    monkeypatch.setattr(buyers, "connect_dashboard", lambda: connection)
    summary = buyers.budget_summary("release", "sector", "LS1 1", "ALL", 2020, 2025, "F", 250000)
    assert summary["scope_label"] == "LS1 1"
    assert cursor.execute.call_args.args == (
        "SELECT * FROM analytics.buyer_budget_summary(%s, %s, %s, %s, %s, %s, %s)",
        ("sector", "LS11", "ALL", 2020, 2025, "F", 250000),
    )
    assert connection.execute.call_args_list[0].args[0] == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
    connection.execute.return_value.fetchone.return_value = ("old-release",)
    cursor.execute.reset_mock()
    with pytest.raises(DashboardDataError, match="different release"):
        buyers.budget_summary("release", "district", "LS1", "A", 2021, 2025, "ALL", 250000)
    cursor.execute.assert_not_called()


def test_comparables_preserve_flat_identity_and_clip_lookback(monkeypatch):
    """The chosen home is a complete address, and early years stop at 1995."""
    seen = []

    def read(signature, statement, parameters):
        """Capture fixed SQL and bound values without making a database connection."""
        seen.append((signature, statement, parameters))
        return [{"subject_type": "F", "candidate_count": 0, "rows": []}]

    monkeypatch.setattr(buyers, "read_buyer_tools", read)
    result = buyers.comparables("release", "ls1 1aa", (" 1 ", "flat 2", " high street "), "A", 1997, 5, 3)
    assert seen[0][2] == ("LS11AA", "1", "FLAT 2", "HIGH STREET", "A", 1995, 1997, 3)
    assert result["start_year"] == 1995 and result["end_year"] == 1997
    assert result["scope_label"] == "LS1"
    with pytest.raises(ValueError, match="address"):
        buyers.comparables("release", "LS11AA", ("1", "STREET"), "A", 2025, 5)
    with pytest.raises(ValueError, match="lookback"):
        buyers.comparables("release", "LS11AA", ("1", "", "STREET"), "A", 2025, 11)
    with pytest.raises(ValueError, match="fifty"):
        buyers.comparables("release", "LS11AA", ("1", "", "STREET"), "A", 2025, 5, True)


@pytest.fixture
def sql_fixture():
    """Install production functions over temporary sources, then roll everything back."""
    if os.getenv("CAPSTONE_TEST_DB") != "1":
        pytest.skip("requires local PostgreSQL for temporary SQL fixtures")
    with connect() as connection, connection.transaction(force_rollback=True):
        verify_target(connection)
        connection.execute("""
            CREATE TEMP TABLE buyer_facts (
                source_file_id bigint, source_row_number bigint,
                matched_postcode text, geography_source_file_id bigint,
                transfer_date date, price_gbp bigint, property_type_code text,
                ppd_category text, old_new_code text, tenure_code text,
                inflation_source_file_id bigint, transaction_month date
            );
            CREATE TEMP TABLE buyer_addresses (
                source_file_id bigint, source_row_number bigint, paon text, saon text, street text
            );
            CREATE TEMP TABLE buyer_reference (
                geography_source_file_id bigint, cpih_source_file_id bigint, reference_month date
            );
            INSERT INTO buyer_reference VALUES (10,20,'2026-03-01');
            CREATE TEMP TABLE buyer_approved (source_file_id bigint, year_status text);
            INSERT INTO buyer_approved VALUES (1,'COMPLETE'), (3,'PROVISIONAL');
            CREATE TEMP TABLE buyer_geography (
                source_file_id bigint, normalized_postcode text, local_authority_code text, region_code text
            );
            INSERT INTO buyer_geography VALUES
                (10,'LS11AA','E08000035','E12000003'),
                (10,'LS12BB','E08000035','E12000003');
            CREATE TEMP TABLE buyer_inflation (source_file_id bigint, month_start date, index_value numeric);
            INSERT INTO buyer_inflation VALUES (20,'2026-03-01',140.8), (20,'2025-06-01',125);
        """)
        statement = (ROOT / "sql/ddl/buyer_tools.sql").read_text(encoding="utf-8")
        replacements = {
            "analytics.buyer_": "pg_temp.buyer_",
            "core.fact_transactions": "pg_temp.buyer_facts",
            "staging.price_paid": "pg_temp.buyer_addresses",
            "analytics.reference_release": "pg_temp.buyer_reference",
            "analytics.vw_approved_property_sources": "pg_temp.buyer_approved",
            "core.dim_geography": "pg_temp.buyer_geography",
            "core.dim_inflation": "pg_temp.buyer_inflation",
        }
        for original, temporary in replacements.items():
            statement = statement.replace(original, temporary)
        connection.execute(statement)
        rows_added = 0

        def add(price, *, postcode="LS11AA", house="1", unit="", street="HIGH STREET",
                sale_date="2025-06-01", category="A", kind="F", old_new="N", tenure="L",
                source=1, geography=10, inflation=20):
            """Make each source row distinct while allowing repeated home identities."""
            nonlocal rows_added
            rows_added += 1
            day = date.fromisoformat(sale_date)
            connection.execute("INSERT INTO pg_temp.buyer_facts VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                               (source, rows_added, postcode, geography, day, price, kind, category,
                                old_new, tenure, inflation, day.replace(day=1)))
            connection.execute("INSERT INTO pg_temp.buyer_addresses VALUES (%s,%s,%s,%s,%s)",
                               (source, rows_added, house, unit, street))

        yield connection, add


def test_sql_budget_counts_inclusive_threshold_and_exact_quartiles(sql_fixture):
    """Exclude other districts, source revisions and nonresidential/out-of-period sales."""
    connection, add = sql_fixture
    add(100, old_new="Y")
    add(200, postcode="LS12BB", house="2", kind="T", tenure="F")
    add(300, house="3", category="B")
    add(400, house="4", sale_date="2024-06-01", old_new=None, tenure=None)
    for changes in ({"postcode": "LS101AA"}, {"kind": "O"}, {"source": 2},
                    {"source": 3}, {"geography": 11}, {"sale_date": "1994-12-31"},
                    {"sale_date": "2026-01-01"}, {"postcode": "INVALID"}):
        add(999, **changes)
    add(0)
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT * FROM pg_temp.buyer_budget_summary('district','LS1','ALL',2024,2025,'ALL',300)")
        result = cursor.fetchone()
        assert (result["count"], result["within_budget_count"], result["within_budget_pct"]) == (4, 3, 75)
        assert (result["q1_gbp"], result["median_gbp"], result["q3_gbp"]) == (175, 250, 325)
        assert (result["min_gbp"], result["max_gbp"]) == (100, 400)
        assert {row["sale_year"]: row["count"] for row in result["by_year"]} == {2024: 1, 2025: 3}
        assert any(row["group_key"] == "UNKNOWN" for row in result["comparisons"])
        for dimension in ("new_build", "tenure"):
            assert sum(row["count"] for row in result["comparisons"] if row["dimension"] == dimension) == 4
        cursor.execute("SELECT * FROM pg_temp.buyer_budget_summary('sector','LS11','A',2024,2025,'F',300)")
        category_a = cursor.fetchone()
        assert (category_a["count"], category_a["within_budget_count"], category_a["median_gbp"]) == (2, 1, 250)
        cursor.execute("SELECT * FROM pg_temp.buyer_budget_summary('postcode','LS13CC','A',2024,2025,'ALL',300)")
        empty = cursor.fetchone()
        assert empty["count"] == empty["within_budget_count"] == 0
        assert empty["within_budget_pct"] is None and empty["median_gbp"] is None
        assert empty["comparisons"] == empty["by_year"] == []
    # Decimal interpolation remains exact even beyond float's exact integer range.
    assert connection.execute("SELECT pg_temp.buyer_percentile(ARRAY[9007199254740993,9007199254740994]::bigint[],0.5)").fetchone() == (Decimal("9007199254740993.5"),)


def test_sql_comparables_keep_flats_distinct_and_reject_ambiguous_latest_prices(sql_fixture):
    """Infer one subject type, keep one recent row per other home, and exclude the subject."""
    connection, add = sql_fixture
    add(100, house="1", unit="flat 1", sale_date="2020-06-01")
    add(150, house="1", unit=" FLAT 1 ")
    add(200, house="1", unit="FLAT 2", sale_date="2024-06-01")
    add(250, house="1", unit="FLAT 2")
    add(300, house="2", postcode="LS12BB")
    add(350, house="3")
    add(350, house="3")
    add(400, house="4")
    add(450, house="4")
    add(900, house="EXCLUDED", postcode="LS101AA")
    add(900, house="EXCLUDED", kind="D")
    add(900, house="EXCLUDED", sale_date="2010-01-01")
    add(500, house="CATEGORY B", category="B")
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT * FROM pg_temp.buyer_recent_comparables('LS11AA','1','FLAT 1','HIGH STREET','A',2021,2025,2)")
        result = cursor.fetchone()
        assert result["subject_type"] == "F" and result["candidate_count"] == 3
        assert [(row["house"], row["unit"]) for row in result["rows"]] == [("1", "FLAT 2"), ("3", "")]
        assert result["rows"][0]["price_gbp"] == 250
        assert all(row["match_scope"] == "Same full postcode" for row in result["rows"])
        cursor.execute("SELECT * FROM pg_temp.buyer_recent_comparables('LS11AA','1','FLAT 1','HIGH STREET','ALL',2021,2025,20)")
        combined = cursor.fetchone()
        assert combined["candidate_count"] == 4
        assert combined["rows"][-1]["postcode"] == "LS12BB"
        cursor.execute("SELECT * FROM pg_temp.buyer_recent_comparables('LS11AA','MISSING','','HIGH STREET','A',2021,2025,20)")
        assert cursor.fetchone() == {"subject_type": None, "candidate_count": 0, "rows": []}
    add(1000, house="1", unit="FLAT 1", kind="D")
    assert connection.execute("SELECT subject_type FROM pg_temp.buyer_recent_comparables('LS11AA','1','FLAT 1','HIGH STREET','A',2021,2025,20)").fetchone() == (None,)


def test_sql_home_details_preserve_missing_inflation_and_selected_unit(sql_fixture):
    """A missing index leaves real price unavailable without losing a recorded sale."""
    connection, add = sql_fixture
    add(100, unit="FLAT 1")
    add(200, unit="FLAT 1", sale_date="2024-06-01")
    add(999, unit="FLAT 2")
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT * FROM pg_temp.buyer_home_details('LS11AA','1','FLAT 1','HIGH STREET','A')")
        result = cursor.fetchall()
    assert len(result) == 2
    assert result[0]["real_price_gbp"] == Decimal("112.64")
    assert result[1]["real_price_gbp"] is None
    assert result[0]["local_authority_code"] == "E08000035"
    assert result[0]["region_code"] == "E12000003"


@LIVE
def test_live_reader_budget_comparables_and_privileges():
    """Check the installed reader API against a narrow real postcode scope."""
    from src.property_sales import search_homes

    signature = live_signature(load_release()[0])
    summary = buyers.budget_summary(signature, "district", "LS1", "A", 2021, 2025, "ALL", 250000)
    assert 0 <= summary["within_budget_count"] <= summary["count"]
    assert summary["min_gbp"] <= summary["q1_gbp"] <= summary["median_gbp"] <= summary["q3_gbp"] <= summary["max_gbp"]
    assert sum(row["count"] for row in summary["by_year"]) == summary["count"]
    home = search_homes("LS1", "A", limit=1, exact_district=True)[0]
    identity = (home["house"], home["unit"], home["street"])
    results = buyers.comparables(signature, home["postcode"], identity, "A", 2025, 5)
    assert len(results["rows"]) <= min(20, results["candidate_count"])
    for row in results["rows"]:
        assert row["postcode"][:-3] == home["postcode"][:-3]
        assert row["property_type"] == results["subject_type"]
        assert (row["postcode"], row["house"], row["unit"], row["street"]) != (home["postcode"], *identity)
    assert buyers.home_details(signature, "A", home["postcode"], identity)
    with connect_dashboard() as connection:
        assert connection.execute("SELECT has_table_privilege(current_user,'core.fact_transactions','SELECT')").fetchone() == (False,)
        assert connection.execute("SELECT has_schema_privilege(current_user,'staging','USAGE')").fetchone() == (False,)
