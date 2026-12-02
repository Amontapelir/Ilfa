"""LTV и экономика кампании: числа из roadmap_and_solution.md должны воспроизводиться."""
from decimal import Decimal

from ilfa.economics import RoiParams, calc, scenarios
from ilfa.ltv.calc import avg_check, ltv_fact, ltv_forecast


def test_fact_and_avg_check():
    assert ltv_fact(["100.10", 200]) == Decimal("300.10")
    assert avg_check(Decimal("30000"), 3) == Decimal("10000.00")
    assert avg_check(Decimal("0"), 0) is None


def test_forecast_formula_with_explicit_assumptions():
    # 10 000 ₽ × 3 платных дня за 12 мес × 3 года × маржа 0,4
    assert ltv_forecast(Decimal("10000"), 3, 12, Decimal("3"), Decimal("0.4")) == Decimal("36000.00")
    # за 6 месяцев наблюдения те же 3 дня означают 6 визитов в год
    assert ltv_forecast(Decimal("10000"), 3, 6, Decimal("3"), Decimal("0.4")) == Decimal("72000.00")
    assert ltv_forecast(None, 3, 12, Decimal("3"), Decimal("0.4")) == Decimal("0.00")
    assert ltv_forecast(Decimal("10000"), 0, 12, Decimal("3"), Decimal("0.4")) == Decimal("0.00")


def test_roi_base_scenario_matches_documented_example():
    r = calc(RoiParams())
    assert r.n_test == 396
    assert r.delta_revenue == Decimal("326700.00") and r.delta_margin == Decimal("130680.00")
    assert r.cost == Decimal("89400.00")
    assert round(r.roi, 2) == Decimal("0.46")
    assert round(r.breakeven_uplift * 100, 1) == Decimal("3.4")


def test_roi_scenarios():
    s = scenarios(RoiParams())
    assert round(s["осторожный"].roi, 2) == Decimal("-0.42")
    assert round(s["оптимистичный"].roi, 2) == Decimal("1.92")
