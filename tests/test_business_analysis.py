"""Test independent business growth arithmetic and read-only SQL compatibility."""

import json
import os
from decimal import Decimal

import pytest
from psycopg.types.json import Jsonb

from src.analysis import REPORTS, execute_report
from src.business_validation import growth
from src.database import ROOT, connect, verify_target
from src.historical import OUTPUT


@pytest.mark.parametrize(("current", "previous", "expected"), [
    ("150", "100", Decimal("50.0000")), ("100", "150", Decimal("-33.3333")),
    ("105.00125", "100", Decimal("5.0013")), ("500", "0", None), (None, "100", None),
])
def test_growth_uses_prior_value_and_decimal_rounding(current, previous, expected):
    """Use the earlier price as denominator and match PostgreSQL decimal rounding."""
    assert growth(current, previous) == expected


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DB") != "1", reason="requires the local database")
def test_live_business_queries_plan_and_national_counts_reconcile():
    """Require every report to plan and national populations to match source coverage.

    An explicit read-only transaction protects project tables while the queries
    are checked against the complete historical profile.
    """
    with connect() as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        verify_target(connection)
        for name in REPORTS:
            sql = (ROOT / "sql/dql" / f"business_{name}.sql").read_text(encoding="utf-8")
            params = {"annual": Jsonb([])} if name == "country_type_growth" else None
            assert connection.execute("EXPLAIN " + sql, params).fetchone()
        rows = execute_report(connection, "national")["rows"]
        assert len(rows) == 62
        assert {(row["sale_year"], row["population"]) for row in rows} == {
            (year, population) for year in range(1995, 2026) for population in ("A", "ALL")
        }
        profile = json.loads((OUTPUT / "profile.json").read_text(encoding="utf-8"))
        assert sum(row["transaction_count"] for row in rows if row["population"] == "ALL") == profile["total_rows"]
