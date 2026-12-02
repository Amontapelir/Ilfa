"""LTV пациента. Деньги — Decimal.

Факт: сумма оплат за наблюдаемый период (12 месяцев выгрузки).
Прогноз — упрощённая модель: средний чек × визитов в год × горизонт × маржа.
Горизонт и маржа — допущения (rules.yaml, секция ltv); повторяемость и отток
по 12 месяцам истории оценить нельзя, поэтому прогноз подписывается как допущение.
"""
from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from ilfa.domain.money import CENT, ZERO, safe_sum


def ltv_fact(amounts: Iterable[object]) -> Decimal:
    """Фактическая выручка по пациенту за период."""
    return safe_sum(amounts)


def avg_check(revenue: Decimal, paid_days: int) -> Decimal | None:
    """Средний чек: выручка на платный день. Нет платных дней — None."""
    if paid_days <= 0:
        return None
    return (revenue / paid_days).quantize(CENT)


def ltv_forecast(check: Decimal | None, paid_days: int, observation_months: int,
                 horizon_years: Decimal, margin: Decimal) -> Decimal:
    """Прогноз валовой прибыли за горизонт (допущение).

    visits_per_year = paid_days × 12 / observation_months.
    """
    if check is None or paid_days <= 0 or observation_months <= 0:
        return ZERO
    per_year = Decimal(paid_days) * 12 / Decimal(observation_months)
    return (check * per_year * horizon_years * margin).quantize(CENT)
