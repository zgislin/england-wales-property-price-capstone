"""Answer small local buying questions through narrowly granted SQL functions.

The budget explorer counts completed sales, rather than advertising homes for
sale. Comparable records share a postcode district and property type, but do not
prove that the homes have the same size or condition. Keep those definitions in
one data module so the dashboard and its CSV downloads use identical evidence.
"""

import argparse
import re

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from .dashboard_data import DashboardDataError, live_signature, load_release
from .database import ConfigurationError, ROOT, connect, connect_dashboard, verify_target
from .postcode_analysis import FIRST_YEAR, LAST_YEAR, normalize

LEVELS = {
    "district": r"GIR|[A-Z]{1,2}[0-9][A-Z0-9]?",
    "sector": r"GIR0|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9]",
    "postcode": r"GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2}",
}
PROPERTY_TYPES = {"ALL", "D", "S", "T", "F"}


def parse_scope(level, value):
    """Use an explicit level because LS11 and sector LS1 1 share a compact key."""
    if level not in LEVELS:
        raise ValueError("Choose a postcode district, sector or full postcode.")
    if not isinstance(value, str):
        return ""
    key = normalize(value)
    return key if re.fullmatch(LEVELS[level], key) else ""


def scope_label(level, key):
    """Restore sector/full-code spacing without changing the lookup identity."""
    if level == "sector":
        return f"{key[:-1]} {key[-1]}"
    if level == "postcode":
        return f"{key[:-3]} {key[-3:]}"
    return key


def validate_years(start_year, end_year):
    """Reject inverted or unreleased years before opening a database connection."""
    if (isinstance(start_year, bool) or isinstance(end_year, bool)
            or not isinstance(start_year, int) or not isinstance(end_year, int)
            or not FIRST_YEAR <= start_year <= end_year <= LAST_YEAR):
        raise ValueError(f"Choose years between {FIRST_YEAR} and {LAST_YEAR}, in order.")


def validate_population(population):
    """Keep the approved Category A and combined definitions explicit."""
    if population not in {"A", "ALL"}:
        raise ValueError("Choose Category A or Categories A and B combined.")


def normalized_address(address):
    """Retain flat/unit identity while matching the database's trimmed addresses."""
    if (not isinstance(address, (tuple, list)) or len(address) != 3
            or any(not isinstance(part, str) for part in address)):
        raise ValueError("Supply the house, flat or unit, and street as an address.")
    result = tuple(part.strip().upper() for part in address)
    if not result[0]:
        raise ValueError("The selected home needs a house number or name.")
    return result


def read_buyer_tools(signature, statement, parameters):
    """Read the release marker and results from one bounded, read-only snapshot.

    The installer pins these functions to the validated release. A later source
    change needs an explicit reinstall, rather than silently mixing two releases.
    Only fixed SQL strings from this module are passed here; values stay bound.
    """
    try:
        with connect_dashboard() as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            connection.execute("SET LOCAL statement_timeout = '5s'")
            marker = connection.execute("SELECT signature FROM analytics.buyer_tools_release").fetchone()
            if marker != (signature,):
                raise DashboardDataError(
                    "The buying tools belong to a different release. Run python -m src.buyer_tools."
                )
            with connection.cursor(row_factory=dict_row) as cursor:
                cursor.execute(statement, parameters)
                return cursor.fetchall()
    except (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable) as error:
        raise DashboardDataError(
            "The buying tools need local setup. Run python -m src.buyer_tools."
        ) from error
    except (ConfigurationError, psycopg.Error, OSError) as error:
        raise DashboardDataError(
            "The buying tools are temporarily unavailable. Check the local database and try a smaller postcode scope."
        ) from error


def budget_summary(signature, level, value, population, start_year, end_year, property_type, budget):
    """Count exact local sales within a budget and keep each price distribution's grain.

    The SQL reads only one district, sector or postcode. It never substitutes an
    average of yearly medians for the median of the selected individual sales.
    """
    key = parse_scope(level, value)
    if not key:
        raise ValueError("Enter a valid identifier for the selected postcode level.")
    validate_population(population)
    validate_years(start_year, end_year)
    if property_type not in PROPERTY_TYPES:
        raise ValueError("Choose a residential property type or all residential types.")
    if isinstance(budget, bool) or not isinstance(budget, int) or not 0 <= budget <= 10**12:
        raise ValueError("The budget must be a whole pound amount between 0 and 1 trillion.")
    rows = read_buyer_tools(
        signature,
        "SELECT * FROM analytics.buyer_budget_summary(%s, %s, %s, %s, %s, %s, %s)",
        (level, key, population, start_year, end_year, property_type, budget),
    )
    result = rows[0]
    result["scope_label"] = scope_label(level, key)
    return result


def comparables(signature, key, address, population, end_year, lookback_years, limit=20):
    """Return one recent sale per other home of the subject's recorded type.

    A district is a transparent search boundary, not a distance radius. Earliest
    or latest years never extend beyond the validated complete-year release.
    """
    postcode = parse_scope("postcode", key)
    if not postcode:
        raise ValueError("Select a home with a valid full postcode.")
    identity = normalized_address(address)
    validate_population(population)
    validate_years(end_year, end_year)
    if (isinstance(lookback_years, bool) or not isinstance(lookback_years, int)
            or not 1 <= lookback_years <= 10):
        raise ValueError("Comparable sales need a lookback between one and ten years.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError("Choose between one and fifty comparable records.")
    start_year = max(FIRST_YEAR, end_year - lookback_years + 1)
    rows = read_buyer_tools(
        signature,
        "SELECT * FROM analytics.buyer_recent_comparables(%s, %s, %s, %s, %s, %s, %s, %s)",
        (postcode, *identity, population, start_year, end_year, limit),
    )
    result = rows[0]
    result.update(scope_label=postcode[:-3], start_year=start_year, end_year=end_year)
    return result


def home_details(signature, population, key, address):
    """Read the selected home's typed history and approved inflation/geography context."""
    postcode = parse_scope("postcode", key)
    if not postcode:
        raise ValueError("Select a home with a valid full postcode.")
    identity = normalized_address(address)
    validate_population(population)
    return read_buyer_tools(
        signature,
        "SELECT * FROM analytics.buyer_home_details(%s, %s, %s, %s, %s)",
        (postcode, *identity, population),
    )


def install():
    """Install the reader's small SQL API and release marker without rewriting facts."""
    live, _, _ = load_release()
    signature = live_signature(live)
    with connect() as connection:
        verify_target(connection)
        connection.execute("SELECT pg_advisory_xact_lock(313426899)")
        connection.execute((ROOT / "sql/ddl/buyer_tools.sql").read_text(encoding="utf-8"))
        connection.execute(sql.SQL(
            "CREATE OR REPLACE VIEW analytics.buyer_tools_release AS SELECT {}::text AS signature"
        ).format(sql.Literal(signature)))
        connection.execute("GRANT SELECT ON analytics.buyer_tools_release TO dashboard_reader")
    return signature


def main(argv=None):
    """Make setup an explicit administrator action, separate from dashboard reruns."""
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        install()
    except (ConfigurationError, DashboardDataError, psycopg.Error, OSError) as error:
        raise SystemExit(f"Could not install the buying tools ({type(error).__name__}).") from error
    print("Budget explorer and comparable-sales functions installed.")


if __name__ == "__main__":
    main()
