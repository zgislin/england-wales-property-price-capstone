"""Check historical selection, reconciliation and year-level recovery boundaries.

Synthetic files and mocked connections exercise orchestration offline. The
opt-in PostgreSQL test checks real COPY rollback using only a temporary table.
"""

from argparse import Namespace
from contextlib import contextmanager
import csv
from datetime import date
from decimal import Decimal
import os
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from psycopg.errors import CheckViolation

from src import load_history as history
from src.database import connect, verify_target
from src.load import copy_rows
from src.profile import POSTCODE_MEMBER, month_span


@pytest.fixture
def reference_inputs(tmp_path, monkeypatch):
    """Provide verified synthetic sources whose counts differ from earlier releases.

    A later CPIH month and two postcode rows ensure validation measures the
    pinned source rather than assuming the original full dataset's row counts.
    """
    cpih = tmp_path / "cpih.csv"
    labels = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
    periods = list(month_span(date(1995, 1, 1), date(2026, 4, 1)))
    with cpih.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerows([("CDID", "L522"), ("Release date", "20-05-2026")])
        writer.writerows((f"{period[:4]} {labels[int(period[-2:]) - 1]}", "140.8")
                         for period in periods)
    postcodes = tmp_path / "postcodes.zip"
    with ZipFile(postcodes, "w") as archive:
        archive.writestr(POSTCODE_MEMBER, ",".join(history.POSTCODE_FIELDS) + "\n"
                         + (",".join(["test"] * len(history.POSTCODE_FIELDS)) + "\n") * 2)
    paths = {history.CPIH.path: cpih, history.POSTCODES.path: postcodes}
    verify = Mock(side_effect=lambda source, manifest: paths[source.path])
    monkeypatch.setattr(history, "verified_file", verify)
    manifest = {history.CPIH.path: {"sha256": "cpih"},
                history.POSTCODES.path: {"sha256": "postcodes"}}
    known = {("CPIH_L522", history.CPIH.path, "cpih"): 2,
             ("ONSPD", history.POSTCODES.path, "postcodes"): 3}
    return known, manifest, len(periods), verify


def test_reference_counts_follow_verified_fresh_sources(reference_inputs):
    """Reuse lookup IDs only after checking this release's independently measured sizes."""
    known, manifest, monthly_count, verify = reference_inputs
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = (2, monthly_count, Decimal("140.8"), 5)
    assert history.reference_ids(connection, known, manifest) == (3, 2)
    assert [call.args[0] for call in verify.call_args_list] == [history.CPIH, history.POSTCODES]
    connection.execute.assert_called_once()


@pytest.mark.parametrize("mismatch", [(1, 376, "140.8", 5), (2, 375, "140.8", 5),
                                      (2, 376, "140.9", 5), (2, 376, "140.8", 4)])
def test_reference_counts_reject_missing_or_changed_dimension_rows(reference_inputs, mismatch):
    """Reject missing lookup rows, a changed reference index or missing property types."""
    known, manifest, _, _ = reference_inputs
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = mismatch
    with pytest.raises(ValueError, match="incomplete or inconsistent"):
        history.reference_ids(connection, known, manifest)


def test_requests_select_inclusive_approved_years():
    """Include both requested endpoints and exclude unapproved reporting years."""
    args = Namespace(all=False, year=None, years=[1995, 1997])
    assert history.requested_years(args) == [1995, 1996, 1997]
    args.years = [2025, 2026]
    with pytest.raises(ValueError, match="1995"):
        history.requested_years(args)


def test_reconciliation_detects_wrong_lookup_or_split_count():
    """Reject balanced year totals that hide a bad split or wrong lookup release."""
    profile = {"counts": {"rows": 2, "matched_postcode": 1, "missing_postcode": 1,
                          "matched_inflation": 2},
               "categories": {"A": 1, "B": 1}, "min_date": "1995-01-01", "max_date": "1995-12-31",
               "min_price": 1, "max_price": 900_000_000}
    metrics = {"source_rows": 2, "staging_rows": 2, "core_rows": 2, "matched": 1,
               "missing": 1, "unmatched": 0, "cpih_matches": 2, "wrong_lookup": 0,
               "category_a": 1, "category_b": 1, "min_date": "1995-01-01",
               "max_date": "1995-12-31", "min_price": 1, "max_price": 900_000_000}
    history.compare_metrics(metrics, profile, [(1, 1, 1), (1, 1, 1)])
    with pytest.raises(ValueError, match="per-file"):
        history.compare_metrics(metrics, profile, [(1, 2, 2), (1, 0, 0)])
    with pytest.raises(ValueError, match="wrong_lookup"):
        history.compare_metrics(metrics | {"wrong_lookup": 1}, profile, [(2, 2, 2)])


def test_atomic_year_rollback_and_recovery(monkeypatch, tmp_path):
    """Leave no success receipt on failure, then allow a complete retry and replay."""
    outcomes = []

    @contextmanager
    def transaction():
        """Model the commit/rollback boundary around an entire reporting year."""
        try:
            yield
        except ValueError:
            outcomes.append("rollback")
            raise
        else:
            outcomes.append("commit")

    connection = Mock(transaction=transaction)
    result = {"core_rows": 2}
    loader = Mock(side_effect=[ValueError("invalid second split"), (result, [7, 8], False),
                               (result, [7, 8], True)])
    monkeypatch.setattr(history, "year_load", loader)
    monkeypatch.setattr(history, "RECEIPTS", tmp_path)
    files = [(None, Path("part1.csv"), {}), (None, Path("part2.csv"), {})]
    evidence = {"years": {"1995": {}}, "files": {}}
    with pytest.raises(ValueError, match="second split"):
        history.run_year(connection, 1995, files, evidence, 3, 2)
    assert (tmp_path / "1995-last-failure.json").exists()
    assert not (tmp_path / "1995.json").exists()
    assert history.run_year(connection, 1995, files, evidence, 3, 2)["status"] == "committed"
    assert history.run_year(connection, 1995, files, evidence, 3, 2)["status"] == "verified"
    assert outcomes == ["rollback", "commit", "commit"]


def test_partial_split_is_rejected_before_copy(monkeypatch):
    """Prevent a half-registered split bundle from silently becoming a partial year."""
    connection = Mock()
    parts = [Mock(path=f"price_paid/pp-1995-part{i}.csv") for i in (1, 2)]
    inputs = [(part, Path(f"p{i}.csv"), {"sha256": str(i)}) for i, part in enumerate(parts, 1)]
    monkeypatch.setattr(history, "registry", lambda conn: {("PRICE_PAID", parts[0].path, "1"): 4})
    copy = Mock()
    monkeypatch.setattr(history, "stage", copy)
    with pytest.raises(ValueError, match="some files"):
        history.year_load(connection, 1995, inputs, {}, {}, 3, 2)
    copy.assert_not_called()


def test_original_2025_is_verification_only(monkeypatch):
    """Preserve the initial 2025 load by reconciling it without a second COPY."""
    connection = Mock()
    item = Mock(path="price_paid/pp-2025.csv")
    inputs = [(item, Path("pp-2025.csv"), {"sha256": "snapshot"})]
    get_registry = Mock(return_value={})
    monkeypatch.setattr(history, "registry", get_registry)
    stage = Mock()
    monkeypatch.setattr(history, "stage", stage)
    with pytest.raises(ValueError, match="committed year"):
        history.year_load(connection, 2025, inputs, {}, {}, 3, 2)
    get_registry.return_value = {("PRICE_PAID", item.path, "snapshot"): 1}
    result = {"core_rows": 1}
    reconcile = Mock(return_value=result)
    monkeypatch.setattr(history, "measure_year", reconcile)
    assert history.year_load(connection, 2025, inputs, {}, {
        "pp-2025.csv": {"counts": {"rows": 1}}
    }, 3, 2) == (result, [1], True)
    stage.assert_not_called()


@pytest.mark.skipif(os.getenv("CAPSTONE_TEST_DB") != "1", reason="requires the dedicated local database")
def test_live_copy_failure_rolls_back_only_its_transaction():
    """Prove a failed COPY rolls back its whole batch while preserving prior commits.

    The fixture is connection-local and disappears on disconnect. Retrying a
    corrected batch demonstrates the same recovery boundary used by year loads.
    """
    with connect() as connection:
        connection.autocommit = True
        verify_target(connection)
        with connection.transaction():
            connection.execute("""
                CREATE TEMP TABLE history_load_test (
                    file_id INTEGER NOT NULL, row_number INTEGER CHECK (row_number > 0),
                    PRIMARY KEY (file_id, row_number)
                )
            """)
            copy_rows(connection, "pg_temp", "history_load_test", ("file_id", "row_number"), [(1, 1)])
        with pytest.raises(CheckViolation), connection.transaction():
            copy_rows(connection, "pg_temp", "history_load_test", ("file_id", "row_number"),
                      [(2, 1), (2, 0)])
        assert connection.execute("SELECT * FROM pg_temp.history_load_test").fetchall() == [(1, 1)]
        with connection.transaction():
            copy_rows(connection, "pg_temp", "history_load_test", ("file_id", "row_number"), [(2, 1)])
        assert connection.execute(
            "SELECT * FROM pg_temp.history_load_test ORDER BY file_id"
        ).fetchall() == [(1, 1), (2, 1)]
