"""ROI-калькулятор в консоли: таблица сценариев по параметрам кампании.

Запуск: python scripts/roi.py --n 618 --uplift 0.05
Значения по умолчанию лежат в ilfa.economics.RoiParams; допущения там помечены.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import fields, replace
from decimal import Decimal

from ilfa.economics import RoiParams, scenarios

HELP = {
    "n_segment": "размер сегмента, человек",
    "reachable_share": "доля доступных для контакта",
    "test_share": "доля тестовой группы",
    "visits_per_returned": "визитов на вернувшегося",
    "avg_check": "средний чек, ₽",
    "margin": "маржа, доля",
    "contact_cost": "стоимость контакта, ₽",
    "launch_cost": "стоимость запуска, ₽",
    "uplift": "прирост конверсии, доля (на столбец базового сценария)",
}


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    defaults = RoiParams()
    for f in fields(RoiParams):
        parser.add_argument(f"--{f.name.replace('_', '-')}", dest=f.name, default=str(getattr(defaults, f.name)),
                            help=f"{HELP[f.name]} (по умолчанию {getattr(defaults, f.name)})")
    args = parser.parse_args(argv)
    p = RoiParams(n_segment=int(args.n_segment), **{
        f.name: Decimal(getattr(args, f.name)) for f in fields(RoiParams) if f.name != "n_segment"})

    def table(params: RoiParams, title: str) -> None:
        print(title)
        print(f"{'Сценарий':<14}{'ΔN':>8}{'ΔR, ₽':>14}{'ΔGM, ₽':>14}{'C, ₽':>12}{'ROI':>9}")
        for name, r in scenarios(params).items():
            roi = "—" if r.roi is None else f"{r.roi * 100:.0f}%"
            print(f"{name:<14}{r.delta_n:>8.1f}{r.delta_revenue:>14,.0f}{r.delta_margin:>14,.0f}{r.cost:>12,.0f}{roi:>9}")
        base = scenarios(params)["базовый"]
        if base.breakeven_uplift is not None:
            print(f"Точка безубыточности: {base.breakeven_uplift * 100:.1f} п.п. при тестовой группе {base.n_test} человек\n")

    table(p, "Рассылка после пилота (тест 80%, постоянный контроль 20%):")
    table(replace(p, test_share=Decimal("0.50")), "Пилот 50/50 (control_share из rules.yaml):")

    print("Допущения: все параметры, кроме размера сегмента и среднего чека, — гипотезы для пилота.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
