"""Protect snapshot approval and reporting arithmetic with focused fixtures.

Source-selection checks run offline. Opt-in PostgreSQL tests use temporary views
and tables to exercise the production SQL's population, median and growth rules.
"""

import os
from decimal import Decimal
from unittest.mock import Mock

import pytest

from src.analytics import annual_sql, approved_rows, provisional_rows
from src.config import PROPERTY_2025
from src.database import ROOT, connect, verify_catalog, verify_target

LIVE = pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DB") != "1", reason="requires local database")


def test_snapshot_approval_pins_checksum():
    """Select the profiled checksum when multiple revisions share a source path."""
    manifest = {PROPERTY_2025.path: {"sha256": "approved"}}
    registry = {("PRICE_PAID", PROPERTY_2025.path, "approved"): 1,
                ("PRICE_PAID", PROPERTY_2025.path, "revision"): 99}
    assert approved_rows([PROPERTY_2025], manifest, registry) == [(1, 2025, 0)]


def test_provisional_admission_requires_balanced_staging_and_fact_counts():
    """Admit a current-year file only after its staged and promoted counts reconcile."""
    connection = Mock()
    registry_result, reconciliation = Mock(), Mock()
    registry_result.fetchall.return_value = [(99,)]
    connection.execute.side_effect = [registry_result, reconciliation]
    reconciliation.fetchone.return_value = (12, 12, 0)
    assert provisional_rows(connection, 3, 2) == [(99, 2026, 0)]
    connection.execute.side_effect = [registry_result, reconciliation]
    reconciliation.fetchone.return_value = (12, 9, 0)
    with pytest.raises(ValueError, match="provisional reporting checks"):
        provisional_rows(connection, 3, 2)


@LIVE
def test_live_snapshot_bundles_exclude_partial_and_overlapping_years():
    """Count one whole file or a complete split pair, excluding ambiguous bundles."""
    with connect() as connection:
        verify_target(connection)
        connection.execute("CREATE TEMP TABLE slots (source_file_id BIGINT, sale_year INTEGER, slot INTEGER)")
        connection.execute("""
            INSERT INTO slots VALUES (1, 1995, 0), (2, 1996, 1),
                (3, 1997, 1), (4, 1997, 2), (5, 1998, 0), (6, 1998, 1), (7, 1998, 2), (8, 2026, 0)
        """)
        statement = (ROOT / "sql/ddl/analytics_foundation.sql").read_text().split(
            "CREATE OR REPLACE VIEW analytics.vw_approved_property_sources AS", 1
        )[1].split("CREATE OR REPLACE VIEW analytics.vw_property_transactions AS", 1)[0]
        connection.execute("CREATE TEMP VIEW selected_slots AS " + statement.replace(
            "analytics.approved_property_snapshot", "pg_temp.slots"))
        assert connection.execute("""
            SELECT source_file_id, year_status FROM selected_slots ORDER BY 1
        """).fetchall() == [(1, "COMPLETE"), (3, "COMPLETE"), (4, "COMPLETE"), (8, "PROVISIONAL")]
        connection.rollback()


@LIVE
def test_live_inflation_uses_exact_decimal_and_guards_bad_values():
    """Verify reference/sale CPIH arithmetic and undefined-value guards in real SQL."""
    with connect() as connection:
        verify_target(connection)
        verify_catalog(connection)
        assert connection.execute("""
            SELECT analytics.real_price(100, 0, 140.8), analytics.real_price(100, NULL, 140.8),
                   ROUND(analytics.real_price(635000, 138.0, 140.8), 2),
                   analytics.price_growth(100, 0)
        """).fetchone() == (None, None, Decimal("647884.06"), None)
        names = connection.execute("""
            SELECT postcode_area, postcode_district, postcode_sector,
                   region_name, country_name, reference_cpih
            FROM analytics.vw_property_transactions
            WHERE source_key = 'price_paid/pp-2025.csv' AND source_row_number = 1
        """).fetchone()
        assert all(names) and names[-1] == Decimal("140.8")


@LIVE
def test_live_annual_aggregation_and_category_populations():
    """Keep A and ALL populations distinct and retain exact even-count midpoint medians."""
    with connect() as connection:
        verify_target(connection)
        connection.execute("""
            CREATE TEMP TABLE transaction_fixture (
                sale_year INTEGER, year_status TEXT, nominal_price_gbp BIGINT,
                real_price_gbp NUMERIC, ppd_category TEXT
            )
        """)
        connection.execute("""
            INSERT INTO transaction_fixture VALUES
                (2025, 'COMPLETE', 100, 120.01, 'A'),
                (2025, 'COMPLETE', 101, 120.02, 'A'),
                (2025, 'COMPLETE', 10000, 18000, 'B')
        """)
        statement = annual_sql("national").replace(
            "CREATE OR REPLACE VIEW analytics.vw_annual_national", "CREATE TEMP VIEW price_fixture"
        ).replace("analytics.vw_property_transactions", "pg_temp.transaction_fixture")
        connection.execute(statement)
        assert connection.execute("""
            SELECT population, transaction_count, median_nominal_gbp, median_real_gbp, low_volume
            FROM price_fixture ORDER BY population
        """).fetchall() == [
            ("A", 2, Decimal("100.5"), Decimal("120.015"), True),
            ("ALL", 3, Decimal("101"), Decimal("120.02"), True),
        ]
        connection.rollback()


@LIVE
def test_live_yoy_requires_consecutive_complete_years():
    """Suppress gap/provisional growth while carrying low-volume comparison warnings."""
    with connect() as connection:
        verify_target(connection)
        connection.execute("""
            CREATE TEMP TABLE annual_fixture (
                reporting_level TEXT, population TEXT, group_key TEXT, group_name TEXT,
                sale_year INTEGER, year_status TEXT, transaction_count BIGINT,
                median_nominal_gbp NUMERIC, median_real_gbp NUMERIC, low_volume BOOLEAN
            )
        """)
        connection.execute("""
            INSERT INTO annual_fixture VALUES
              ('region', 'A', 'one', 'One', 2022, 'COMPLETE', 50, 100, 100, FALSE),
              ('region', 'A', 'one', 'One', 2024, 'COMPLETE', 40, 150, 150, FALSE),
              ('region', 'A', 'one', 'One', 2025, 'COMPLETE', 10, 170, 180, TRUE),
              ('region', 'A', 'one', 'One', 2026, 'PROVISIONAL', 40, 230, 240, FALSE)
        """)
        statement = (ROOT / "sql/ddl/analytics_growth.sql").read_text().split(
            "CREATE OR REPLACE FUNCTION", 1
        )[0].replace("CREATE OR REPLACE VIEW analytics.vw_annual_growth", "CREATE TEMP VIEW growth_fixture"
        ).replace("analytics.vw_annual_prices", "pg_temp.annual_fixture")
        connection.execute(statement)
        assert connection.execute("""
            SELECT sale_year, yoy_real_pct, comparison_low_volume FROM growth_fixture ORDER BY sale_year
        """).fetchall() == [(2022, None, None), (2024, None, None), (2025, Decimal("20"), True),
                             (2026, None, None)]
        connection.rollback()
