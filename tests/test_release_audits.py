"""Check new source releases against their own independent measurements."""

from copy import deepcopy
from decimal import Decimal
import json
from unittest.mock import Mock

import pytest

from src import analytics
from src.analytics_audit import audit_differences as analytical_differences
from src.config import CPIH, POSTCODES
from src.history_audit import audit_differences as historical_differences


def measurements():
    """Return a tiny independent profile with varied join statuses and categories."""
    return {
        "total_rows": 7, "snapshots": {"price_paid/pp-1995.csv": "first", "price_paid/pp-2025.csv": "last"},
        "years": {
            "1995": {"counts": {"rows": 3, "matched_inflation": 3, "matched_postcode": 2,
                                "missing_postcode": 1}, "categories": {"A": 3},
                     "min_date": "1995-01-01", "max_date": "1995-12-31",
                     "min_price": 1, "max_price": 300, "median_price": 100},
            "2025": {"counts": {"rows": 4, "matched_inflation": 4, "matched_postcode": 3,
                                "unmatched_postcode": 1}, "categories": {"A": 3, "B": 1},
                     "min_date": "2025-01-01", "max_date": "2025-12-31",
                     "min_price": 2, "max_price": 900, "median_price": 200},
        },
    }


def test_analytical_audit_reconciles_revised_sources_and_rejects_mismatch():
    """Accept source-based expectations while detecting a lost row or one-penny error."""
    profile = measurements()
    monthly = {"2025-01": [Decimal("125")], "2026-03": [Decimal("140.8")]}
    example = ["uuid", "100", "2025-01-01 00:00"]
    report = {
        "coverage": {"rows": [("COMPLETE", 7, 7, 1, Decimal("140.8"), 1, 1, 1, 2)]},
        "selected_complete_files_years": (2, 2),
        "worked_example": {"rows": [(100, Decimal("125"), Decimal("140.8"), Decimal("112.64"))]},
        "national_all_years": {"rows": [(7, 2, 1995, 2025, 2)]},
        "national_2025": {"rows": [("A", 3, Decimal("150"), Decimal("180")),
                                   ("ALL", 4, Decimal("200"), Decimal("225"))]},
        "region_2025": {"rows": [(3, 2)]},
        "sector_2025": {"rows": [(3, 2, 2, 2)]},
    }
    assert analytical_differences(report, profile, monthly, example) == []
    changed = deepcopy(report)
    changed["coverage"]["rows"][0] = ("COMPLETE", 8, 7, 1, Decimal("140.8"), 1, 1, 1, 2)
    changed["worked_example"]["rows"] = [(100, Decimal("125"), Decimal("140.8"), Decimal("112.63"))]
    assert analytical_differences(changed, profile, monthly, example) == ["complete_coverage", "worked_example"]


def test_historical_audit_uses_measured_reference_counts():
    """Compare loaded lookup sizes with this release's measurements, not fixed totals."""
    profile = measurements()
    manifest = {CPIH.path: {"sha256": "cpih"}, POSTCODES.path: {"sha256": "postcodes"}}
    lookups = {"postcode_rows": 57, "cpih_rows": 13, "property_types": 5}
    report = {
        "coverage": {"rows": [{"transactions": 7}]},
        "years": {"rows": [{"year": int(year), "transactions": row["counts"]["rows"],
                             "earliest_date": row["min_date"], "latest_date": row["max_date"],
                             "lowest_price": row["min_price"], "highest_price": row["max_price"]}
                            for year, row in profile["years"].items()]},
        "annual_median": {"rows": [{"year": int(year), "median_price": str(row["median_price"])}
                                    for year, row in profile["years"].items()]},
        "postcode_status": {"rows": [{"postcode_match_status": status, "transactions": count}
                                     for status, count in (("MATCHED", 5), ("MISSING_POSTCODE", 1),
                                                           ("UNMATCHED_POSTCODE", 1))]},
        "lookup_joins": {"rows": [{"joined_rows": 7, "monthly_matches": 7, "postcode_matches": 5}]},
        "categories": {"rows": [{"ppd_category": "A", "transactions": 6},
                                  {"ppd_category": "B", "transactions": 1}]},
        "duplicate_source_positions": {"rows": []},
        "duplicate_uuid_groups": {"rows": [{"duplicate_uuid_groups": 0}]},
        "snapshot_registry": {"rows": [
            *({"dataset": "PRICE_PAID", "source_key": path, "sha256": digest}
              for path, digest in profile["snapshots"].items()),
            {"dataset": "ONSPD", "source_key": POSTCODES.path, "sha256": "postcodes"},
            {"dataset": "CPIH_L522", "source_key": CPIH.path, "sha256": "cpih"},
        ]},
        "lookup_tables": {"rows": [{"staged_property_rows": 7, **lookups}]},
    }
    assert historical_differences(report, profile, manifest, lookups) == []
    report["lookup_tables"]["rows"][0]["cpih_rows"] = 12
    assert historical_differences(report, profile, manifest, lookups) == ["lookup_tables"]


@pytest.mark.parametrize("cache_count", [7, 8])
def test_national_cache_checks_current_profile(tmp_path, monkeypatch, cache_count):
    """Reject a refreshed cache whose complete population differs from the source profile."""
    (tmp_path / "profile.json").write_text(json.dumps({"total_rows": 7}))
    monkeypatch.setattr(analytics, "OUTPUT", tmp_path)
    monkeypatch.setattr(analytics, "verify_target", lambda connection: None)
    connection = Mock()
    connection.execute.return_value.fetchone.side_effect = [(4, cache_count, 100), ([{}],)]
    connection.execute.return_value.fetchall.return_value = []
    if cache_count == 7:
        assert analytics.cache_national(connection)["complete_transactions"] == 7
    else:
        with pytest.raises(ValueError, match="approved source profile"):
            analytics.cache_national(connection)
