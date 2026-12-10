"""Install and read recorded home sales for full postcodes."""

import re
from math import exp, expm1, log
from statistics import linear_regression

import psycopg
from psycopg.rows import dict_row

from .database import ConfigurationError, ROOT, connect, connect_dashboard, verify_target
from .dashboard_data import DashboardDataError, LOW_VOLUME
from . import postcode_analysis


def full_postcode(value):
    """Return the compact key for a full postcode, if valid."""
    key = postcode_analysis.normalize(value)
    return key if re.fullmatch(r"GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2}", key) else ""


def sales(key, population):
    """Read the address and sale fields for one indexed postcode."""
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
    """Apply the fitted local annual growth rate to the home's last sale price."""
    last_year = postcode_analysis.LAST_YEAR
    first_year = last_year - 9
    sale_year = last_sale["sale_date"].year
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
    """Install the postcode-scoped lookup without granting direct table access."""
    try:
        with connect() as connection:
            verify_target(connection)
            connection.execute((ROOT / "sql/ddl/property_sales.sql").read_text(encoding="utf-8"))
    except (ConfigurationError, psycopg.Error) as error:
        raise SystemExit(f"Could not install the home sales lookup ({type(error).__name__}).") from error
    print("Home sales lookup installed.")


if __name__ == "__main__":
    main()
