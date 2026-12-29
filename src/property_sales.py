"""Read homes through narrow database functions instead of exposing raw tables.

Postcode searches return distinct address identities; sale history keeps each
recorded transaction. Keeping those grains separate avoids listing a home once
for every time it sold.
"""

import re
from decimal import Decimal
from math import exp, expm1, log
from statistics import linear_regression

import psycopg
from psycopg.rows import dict_row

from .database import ConfigurationError, ROOT, connect, connect_dashboard, verify_target
from .dashboard_data import DashboardDataError, LOW_VOLUME
from . import postcode_analysis


def latest_postcode_median(rows):
    """Calculate the latest observed calendar-year median from one full postcode.

    A postcode may have no sales in the final release year. Keep the actual
    observation year and count rather than relabelling older evidence as current.
    Use the same recorded sales and population as the home's postcode chart.
    """
    eligible = [row for row in rows if row["price_gbp"] > 0
                and row["sale_date"].year <= postcode_analysis.LAST_YEAR]
    if not eligible:
        return None
    year = max(row["sale_date"].year for row in eligible)
    selected = [row for row in eligible if row["sale_date"].year == year]
    prices = sorted(Decimal(str(row["price_gbp"])) for row in selected)
    middle = len(prices) // 2
    median = prices[middle] if len(prices) % 2 else (prices[middle - 1] + prices[middle]) / 2
    return {"year": year, "median_gbp": median, "sale_count": len(prices),
            "latest_sale_date": max(row["sale_date"] for row in selected)}


def full_postcode(value):
    """Require a complete postcode so a sale-history lookup stays narrowly scoped."""
    key = postcode_analysis.normalize(value)
    return key if re.fullmatch(r"GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2}", key) else ""


def search_postcode(value):
    """Require a digit to avoid a broad area search such as ``LS``.

    This is a literal prefix: ``LS1`` also finds ``LS10`` through ``LS19``.
    District-only filtering is an explicit, separate choice in ``search_homes``.
    """
    key = postcode_analysis.normalize(value)
    return key if re.fullmatch(r"GIR0A{0,2}|[A-Z]{1,2}[0-9][A-Z0-9]?(?:[0-9][A-Z]{0,2})?", key) else ""


def search_homes(prefix, population, after=None, limit=50, exact_district=False):
    """Return at most limit + 1 distinct addresses, ordered by their full identity.

    Display the first ``limit`` rows and use their final
    ``(postcode, house, unit, street)`` tuple as the next page's ``after`` cursor.
    The extra row indicates that another page is available. This keyset cursor
    avoids increasingly expensive OFFSET scans and keeps flats distinct.
    """
    key = search_postcode(prefix)
    if not key or population not in {"A", "ALL"}:
        return []
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Home search page size must be between 1 and 100.")
    if not isinstance(exact_district, bool):
        raise ValueError("Exact district selection must be true or false.")
    cursor_key = (None, "", "", "")
    if after is not None:
        # Validate the shape first, so subsequent postcode checks only see strings.
        if (not isinstance(after, (tuple, list)) or len(after) != 4
                or any(not isinstance(value, str) for value in after)):
            raise ValueError("The home search page cursor does not match this postcode search.")
        full_key = full_postcode(key)
        matching_postcode = full_postcode(after[0]) == after[0] and after[0].startswith(key)
        if full_key:
            matching_scope = after[0] == key
        else:
            matching_scope = not exact_district or len(after[0]) == len(key) + 3
        if not matching_postcode or not matching_scope:
            raise ValueError("The home search page cursor does not match this postcode search.")
        cursor_key = tuple(after)
    try:
        with connect_dashboard() as connection, connection.cursor(row_factory=dict_row) as cursor:
            # These UI requests only read; a short timeout bounds interactive waits.
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SET LOCAL statement_timeout = '5s'")
            cursor.execute("SELECT * FROM analytics.search_homes(%s, %s, %s, %s, %s, %s, %s, %s)",
                           (key, population, *cursor_key, limit + 1, exact_district))
            return cursor.fetchall()
    except psycopg.errors.UndefinedFunction as error:
        raise DashboardDataError(
            "The home address search needs local setup. Run python -m src.property_sales."
        ) from error
    except (ConfigurationError, psycopg.Error, OSError) as error:
        raise DashboardDataError("The home address search is temporarily unavailable.") from error


def sales(key, population):
    """Read one indexed postcode, then let the caller select one address's history.

    The database function exposes only the address/date/price fields needed by
    the dashboard, without granting access to the source staging table.
    """
    try:
        with connect_dashboard() as connection, connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SET LOCAL statement_timeout = '5s'")
            cursor.execute("SELECT * FROM analytics.property_sales(%s, %s)", (key, population))
            return cursor.fetchall()
    except psycopg.errors.UndefinedFunction as error:
        raise DashboardDataError(
            "The home sales lookup needs local setup. Run python -m src.property_sales."
        ) from error
    except (ConfigurationError, psycopg.Error, OSError) as error:
        raise DashboardDataError("Recorded home sales are temporarily unavailable.") from error


def project_price(signature, key, population, last_sale, target_year):
    """Apply a local median trend to the last sale; this is a projection.

    Fit log medians so the slope represents compound annual growth. Try the
    smallest geography first, widening only when its recent evidence is too thin.
    """
    last_year = postcode_analysis.LAST_YEAR
    first_year = last_year - 9
    sale_year = last_sale["sale_date"].year
    # Avoid extending a recent ten-year trend from a much older individual sale.
    if sale_year < first_year:
        return None

    district = key[:-3]
    sector = f"{district} {key[-3]}"
    area = re.match(r"[A-Z]+", district)[0]
    for level, name in (("sector", sector), ("district", district), ("area", area)):
        rows = postcode_analysis.annual(
            signature, level, area, district if level != "area" else "",
            sector if level == "sector" else "", population,
        )
        samples = [
            (row["sale_year"], log(row["median_nominal_gbp"]))
            for row in rows
            if first_year <= row["sale_year"] <= last_year
            and row["transaction_count"] >= LOW_VOLUME
            and row["median_nominal_gbp"] is not None
            and row["median_nominal_gbp"] > 0
        ]
        # Five eligible years and a recent endpoint make a sparse fit less fragile.
        if len(samples) >= 5:
            years, log_prices = zip(*samples)
            if max(years) < last_year - 1:
                continue
            slope, _ = linear_regression(years, log_prices)
            return {
                "price": last_sale["price_gbp"] * exp(slope * (target_year - sale_year)),
                "annual_rate": expm1(slope),
                "geography": f"postcode {level} {name}",
                "years": (min(years), max(years)),
            }
    return None


def main():
    """Verify the target before installing the narrowly scoped reader functions."""
    try:
        with connect() as connection:
            verify_target(connection)
            connection.execute((ROOT / "sql/ddl/property_sales.sql").read_text(encoding="utf-8"))
    except (ConfigurationError, psycopg.Error) as error:
        raise SystemExit(f"Could not install the home sales lookup ({type(error).__name__}).") from error
    print("Home sales lookup installed.")


if __name__ == "__main__":
    main()
