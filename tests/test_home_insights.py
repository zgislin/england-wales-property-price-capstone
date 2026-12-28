"""Check historical-price interpretation and repayment arithmetic on small examples."""

from datetime import date
from decimal import Decimal

import pytest

from src.home_insights import annual_change, monthly_payment, price_changes


def test_nominal_gain_can_be_a_real_loss_and_uses_actual_holding_period():
    """Inflation can reverse the sign even when the amount paid increased."""
    history = [
        {"sale_date": date(2020, 1, 1), "price_gbp": 100000, "real_price_gbp": Decimal("160000")},
        {"sale_date": date(2025, 1, 1), "price_gbp": 150000, "real_price_gbp": Decimal("150000")},
    ]
    result = price_changes(list(reversed(history)))
    assert result["nominal_change_gbp"] == 50000
    assert result["real_change_gbp"] == -10000
    assert result["nominal_annual_pct"] == pytest.approx(8.445, abs=0.01)
    assert result["real_annual_pct"] < 0
    assert result["first_sale_date"] == date(2020, 1, 1)


def test_ambiguous_endpoints_and_same_day_records_do_not_invent_growth():
    """Two conflicting prices on one endpoint date cannot select a reliable price."""
    rows = [
        {"sale_date": "2000-01-01", "price_gbp": 100},
        {"sale_date": "2000-01-01", "price_gbp": 150},
        {"sale_date": "2025-01-01", "price_gbp": 300},
    ]
    assert "Conflicting" in price_changes(rows)["status"]
    assert "different" in price_changes(rows[:2])["status"]
    assert "No recorded" in price_changes([])["status"]


def test_repeated_identical_records_and_missing_cpih_keep_nominal_change():
    """Duplicate deeds need not change an endpoint; absent CPIH must stay missing."""
    rows = [
        {"sale_date": "2000-01-01", "price_gbp": 100},
        {"sale_date": "2000-01-01", "price_gbp": 100},
        {"sale_date": "2025-01-01", "price_gbp": 200},
    ]
    result = price_changes(rows)
    assert result["nominal_change_pct"] == 100
    assert result["real_change_gbp"] is None and result["real_annual_pct"] is None
    assert annual_change(1, 1000000, 1 / 365) is None


def test_monthly_repayments_include_zero_interest_and_full_deposit():
    """Check independent well-known payment values and the zero-interest boundary."""
    assert monthly_payment(100000, 0, 5, 25) == pytest.approx(584.59, abs=0.01)
    assert monthly_payment(120000, 0, 0, 10) == 1000
    assert monthly_payment(120000, 0, 1e-16, 10) == pytest.approx(1000)
    assert monthly_payment(250000, 100, 5, 25) == 0
    assert monthly_payment(100000, 20, 5, 25) < monthly_payment(100000, 0, 5, 25)


@pytest.mark.parametrize("arguments", [(-1, 10, 5, 25), (100, 101, 5, 25), (100, 0, -1, 25), (100, 0, 5, 0), (100, 0, 5, True)])
def test_invalid_mortgage_assumptions_are_rejected(arguments):
    """Invalid percentages or terms should not produce plausible-looking payments."""
    with pytest.raises(ValueError):
        monthly_payment(*arguments)
