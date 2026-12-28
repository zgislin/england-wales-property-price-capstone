"""Explain a recorded home's price changes and illustrative borrowing costs.

Keep these calculations independent of Streamlit and PostgreSQL so a learner
can check them with a few sale rows. A price change describes the sale prices;
it does not include rental income, renovations, tax or transaction costs.
"""

from datetime import date, datetime
from decimal import Decimal
from math import expm1, isfinite, log, log1p


def recorded_date(value):
    """Accept database dates and ISO cache dates using the same calendar day."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def annual_change(first, last, years):
    """Compound over the actual holding period instead of dividing total growth."""
    if first is None or last is None or first <= 0 or last <= 0 or years <= 0:
        return None
    # Log/expm1 is stable for both small changes and long holding periods.
    try:
        rate = expm1(log(float(last / first)) / years) * 100
    except (OverflowError, ValueError, ZeroDivisionError):
        return None
    return rate if isfinite(rate) else None


def price_changes(history):
    """Compare unambiguous earliest/latest dates, including losses and real values.

    Several deeds may share one date. If their endpoint prices differ, choosing
    one would invent a starting or finishing price, so explain the ambiguity.
    Repeated identical records do not change an endpoint's price.
    """
    if not history:
        return {"status": "No recorded sales are available."}
    rows = sorted(history, key=lambda row: recorded_date(row["sale_date"]))
    first_date = recorded_date(rows[0]["sale_date"])
    last_date = recorded_date(rows[-1]["sale_date"])
    if first_date == last_date:
        return {"status": "Two different recorded sale dates are needed to compare price changes."}
    first_rows = [row for row in rows if recorded_date(row["sale_date"]) == first_date]
    last_rows = [row for row in rows if recorded_date(row["sale_date"]) == last_date]
    if len({row["price_gbp"] for row in first_rows}) != 1 or len({row["price_gbp"] for row in last_rows}) != 1:
        return {"status": "Conflicting prices on an endpoint date prevent a reliable price-change comparison."}
    first, last = first_rows[0], last_rows[0]
    first_price, last_price = Decimal(str(first["price_gbp"])), Decimal(str(last["price_gbp"]))
    if first_price <= 0 or last_price <= 0:
        return {"status": "Positive recorded prices are needed at both endpoints."}
    years = (last_date - first_date).days / 365.2425
    real_first = first.get("real_price_gbp")
    real_last = last.get("real_price_gbp")
    if real_first is not None:
        real_first = Decimal(str(real_first))
    if real_last is not None:
        real_last = Decimal(str(real_last))
    real_change = real_percent = None
    if real_first is not None and real_last is not None and real_first > 0:
        real_change = real_last - real_first
        real_percent = real_change / real_first * 100
    return {
        "status": "Available", "first_sale_date": first_date, "last_sale_date": last_date,
        "holding_years": years, "nominal_change_gbp": last_price - first_price,
        "nominal_change_pct": (last_price / first_price - 1) * 100,
        "nominal_annual_pct": annual_change(first_price, last_price, years),
        "real_change_gbp": real_change, "real_change_pct": real_percent,
        "real_annual_pct": annual_change(real_first, real_last, years),
    }


def monthly_payment(price, deposit_percent, annual_rate_percent, years):
    """Calculate a level repayment mortgage with explicit, editable assumptions.

    This is the amortisation formula for a constant rate and monthly payments.
    Zero interest needs its own branch because the general formula divides by
    zero there. A full deposit gives a zero mortgage, not a missing result.
    """
    values = (price, deposit_percent, annual_rate_percent, years)
    if any(not isfinite(float(value)) for value in values):
        raise ValueError("Mortgage assumptions must be finite numbers.")
    if price < 0 or not 0 <= deposit_percent <= 100 or not 0 <= annual_rate_percent <= 100:
        raise ValueError("Choose a positive price and percentages between 0 and 100.")
    if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 50:
        raise ValueError("Choose a whole mortgage term between 1 and 50 years.")
    loan = float(price) * (1 - float(deposit_percent) / 100)
    months = years * 12
    monthly_rate = float(annual_rate_percent) / 100 / 12
    if monthly_rate == 0:
        return loan / months
    # log1p/expm1 avoids subtracting two almost equal numbers at very low rates.
    denominator = -expm1(-months * log1p(monthly_rate))
    return loan * monthly_rate / denominator
