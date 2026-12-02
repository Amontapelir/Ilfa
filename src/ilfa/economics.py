"""Экономика кампании. Единственный источник формул для scripts/roi.py и дашборда.

Все значения по умолчанию, кроме размера сегмента и среднего чека, — допущения
(гипотезы для пилота), а не факты о клинике. Деньги — Decimal.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

D = Decimal


@dataclass(frozen=True)
class RoiParams:
    """Параметры расчёта."""

    n_segment: int = 618                 # факт аудита: без визита более 180 дней на 30.09.2026
    reachable_share: Decimal = D("0.80")  # допущение: доля, до которой можно дозвониться
    test_share: Decimal = D("0.80")       # допущение: рассылка после пилота, 20% остаётся контролем
    visits_per_returned: Decimal = D("1.5")  # допущение
    avg_check: Decimal = D("11000")       # факт аудита: медиана платного дня, ₽
    margin: Decimal = D("0.40")           # допущение
    contact_cost: Decimal = D("150")      # допущение: контакт с учётом времени администратора, ₽
    launch_cost: Decimal = D("30000")     # допущение: запуск кампании без разработки, ₽
    uplift: Decimal = D("0.05")           # гипотеза пилота: прирост конверсии, доля (5 п.п.)


@dataclass(frozen=True)
class RoiResult:
    """Итог расчёта по одному сценарию."""

    n_test: int
    delta_n: Decimal
    delta_revenue: Decimal
    delta_margin: Decimal
    cost: Decimal
    roi: Decimal | None
    breakeven_uplift: Decimal | None


SCENARIOS = {"осторожный": D("0.02"), "базовый": D("0.05"), "оптимистичный": D("0.10")}


def calc(p: RoiParams) -> RoiResult:
    """ΔN = N_тест × прирост; ΔR = ΔN × визиты × чек; ΔGM = ΔR × маржа; C = N_тест × контакт + запуск."""
    n_test = int((D(p.n_segment) * p.reachable_share * p.test_share).quantize(D("1"), rounding=ROUND_HALF_UP))
    delta_n = D(n_test) * p.uplift
    delta_r = delta_n * p.visits_per_returned * p.avg_check
    delta_gm = delta_r * p.margin
    cost = D(n_test) * p.contact_cost + p.launch_cost
    roi = (delta_gm - cost) / cost if cost else None
    per_uplift = D(n_test) * p.visits_per_returned * p.avg_check * p.margin
    breakeven = cost / per_uplift if per_uplift else None
    return RoiResult(n_test, delta_n, delta_r.quantize(D("0.01")), delta_gm.quantize(D("0.01")),
                     cost.quantize(D("0.01")), roi, breakeven)


def scenarios(p: RoiParams) -> dict[str, RoiResult]:
    """Три сценария прироста: осторожный, базовый, оптимистичный."""
    return {name: calc(replace(p, uplift=u)) for name, u in SCENARIOS.items()}


PILOT_TEST_SHARE = D("0.50")  # пилот 50/50, синхронно с recommendations.pilot.control_share в rules.yaml


def pilot_scenarios(p: RoiParams = RoiParams()) -> dict[str, RoiResult]:
    """Сценарии для самого пилота: тест 50%, контроль 50%."""
    return scenarios(replace(p, test_share=PILOT_TEST_SHARE))