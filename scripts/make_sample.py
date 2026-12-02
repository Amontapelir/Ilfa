"""Генератор синтетических карточек визитов в data/sample.

Реальных данных здесь нет: фамилии «Фамилия N», врачи «Врач …». По умолчанию 5 файлов,
каждый показывает свой сценарий (имплант, незавершённое лечение, гигиена, ребёнок, карантин).
`--extra N` добавляет N случайных карточек для наглядного дашборда (seed фиксирован).

Запуск: python scripts/make_sample.py [--out data/sample] [--extra 300]
"""
from __future__ import annotations

import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from xls_writer import write_xls

HEADER = ["Наименование", "Врач", "Количество", "Цена", "Сумма"]
DOC_A, DOC_B = "Врач Тестов А.", "Врач Образцов Б."

# (название, цена) — условный прайс для случайных карточек.
PRICE_LIST = [
    ("Профессиональная гигиена полости рта", 5000), ("Лечение кариеса", 6000),
    ("Лечение глубокого кариеса", 9000), ("Прием (осмотр, консультация) врача-стоматолога первичный", 1500),
    ("Инфильтрационная анестезия", 800), ("Компьютерная томография (КТ) 2х челюстей", 3000),
    ("Ортодонтическая коррекция (плановое посещение)", 4000), ("Лечение кариеса молочного зуба", 4500),
    ("Керамическая коронка", 30000), ("Установка имплантата", 22000),
]


def visit_rows(number: int, day: date, n: int, gender: str, lines: list[tuple], comment: str = "") -> list[list]:
    """Строки листа одной карточки в том же порядке, что в выгрузке клиники."""
    rows: list[list] = [
        ["№", float(number)], ["Дата визита", day.strftime("%d.%m.%Y")], ["Склад"],
        ["Фамилия", f"Фамилия {n}"], ["Имя", f"Имя {n}"], ["Пол", gender], ["Контрагент"],
        ["Автор", "Автор 1"], ["Комментарий", comment], [], ["Товары и услуги"], HEADER,
    ]
    rows += [[name, doctor, float(qty), float(price), float(amount)] for name, doctor, qty, price, amount in lines]
    return rows


def scenarios() -> list[tuple[int, date, int, str, list[tuple], str]]:
    """Пять сценарных карточек. Последняя задаёт дату расчёта (28.09.2026)."""
    return [
        (900001, date(2025, 10, 15), 901, "Жен", [
            ("Установка имплантата", DOC_A, 1, 22000, 22000),
            ("Цельноциркониевая коронка на имплантат", DOC_A, 1, 50000, 45000),
            ("Инфильтрационная анестезия", DOC_A, 1, 800, 800)], ""),
        (900002, date(2025, 11, 3), 902, "Муж", [
            ("Установка имплантата", DOC_B, 1, 22000, 22000),
            ("Расходная часть имплантации", DOC_B, 1, 28000, 28000)], "План: коронка после приживления"),
        (900003, date(2026, 2, 10), 903, "", [
            ("Профессиональная гигиена полости рта", DOC_A, 1, 5000, 5000),
            ("Прием (осмотр, консультация) врача-стоматолога первичный", DOC_A, 1, 1500, 0)], ""),
        (900004, date(2026, 3, 5), 904, "Жен", [
            ("Лечение кариеса молочного зуба", DOC_B, 1, 4500, 4500),
            ("Инфильтрационная анестезия", DOC_B, 1, 800, 800)], ""),
        (900005, date(2026, 9, 28), 905, "Муж", [
            ("Лечение глубокого кариеса", DOC_A, 1, 9000, 9000),
            ("Профессиональная гигиена полости рта", DOC_A, 1, 5000, 4500),
            ("", DOC_A, 1, 100, 100)], "Строка без названия услуги уйдёт в карантин"),
    ]


def make_sample(out: Path, extra: int = 0) -> list[Path]:
    """Создаёт файлы в `out`, возвращает их пути."""
    out.mkdir(parents=True, exist_ok=True)
    cards = scenarios()
    rng = random.Random(42)
    start = date(2025, 10, 1)
    for i in range(extra):
        day = start + timedelta(days=rng.randrange(0, 360))
        picks = rng.sample(PRICE_LIST, rng.randint(1, 3))
        lines = [(name, rng.choice([DOC_A, DOC_B]), 1, price, price * rng.choice([1, 1, 1, 0.9])) for name, price in picks]
        n = 9100 + rng.randrange(0, max(extra // 2, 5))  # 9100+ сортируется после 901–905: сценарные пациенты получают id 1–5
        cards.append((900100 + i, day, n, ["Жен", "Муж", ""][n % 3], lines, ""))  # пол у пациента постоянный
    paths = []
    for number, day, n, gender, lines, comment in cards:
        path = out / f"Визит № {number}.xls"
        write_xls(path, visit_rows(number, day, n, gender, lines, comment))
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "data" / "sample"))
    parser.add_argument("--extra", type=int, default=0, help="сколько случайных карточек добавить")
    args = parser.parse_args(argv)
    paths = make_sample(Path(args.out), args.extra)
    print(f"создано файлов: {len(paths)} в {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
