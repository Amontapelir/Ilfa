"""Эталонный пересчёт цифр аудита: README, презентация и architecture.md сверяются с этим выводом.

Запуск после `ilfa ingest` и `ilfa build` на полной выгрузке:
    python scripts/audit.py > docs/audit_report.md
"""
from __future__ import annotations

import sys

from ilfa.db import connect
from ilfa.pipeline import quality_report


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    con = connect()
    q = quality_report(con)
    one = lambda sql: con.execute(sql).fetchall()[0][0]  # noqa: E731
    day_sql = ("SELECT {agg}(d) FROM (SELECT vi.patient_id, vi.visit_date, SUM(vs.amount) AS d "
               "FROM visits vi JOIN visit_services vs USING (visit_id) GROUP BY 1, 2 HAVING SUM(vs.amount) > 0)")
    print(f"# Аудит (дата расчёта: {one('SELECT MAX(calculated_at) FROM segments')})\n")
    print("| Показатель | Значение |")
    print("|---|---|")
    print(f"| Файлов загружено / ошибок | {q['files_loaded']} / {q['files_failed']} |")
    print(f"| Период | {q['first_visit']} – {q['last_visit']} |")
    print(f"| Пациентов | {q['patients']} (пол неизвестен: {q['patients_gender_unknown']}) |")
    print(f"| Строк услуг raw / core | {one('SELECT COUNT(*) FROM raw_lines')} / {q['service_lines']} |")
    print(f"| Названий услуг / врачей | {one('SELECT COUNT(*) FROM services')} / {one('SELECT COUNT(*) FROM doctors')} |")
    print(f"| Сумма по «Сумма» / по «Кол-во × Цена» | {q['revenue_amount']} / {q['revenue_list']} |")
    print(f"| Платный день, среднее / медиана | {one(day_sql.format(agg='AVG')):,.0f} / "
          f"{one(day_sql.format(agg='MEDIAN')):,.0f} ₽ |")
    print(f"| Выручка на платящего, среднее / медиана | "
          f"{one('SELECT AVG(monetary) FROM features WHERE monetary > 0'):,.0f} / "
          f"{one('SELECT MEDIAN(monetary) FROM features WHERE monetary > 0'):,.0f} ₽ |")
    print(f"| Доля выручки топ-20% | {one('SELECT share FROM v_concentration WHERE quintile = 1') * 100:.0f}% |")
    for d in (90, 180, 270):
        print(f"| Без визита более {d} дней | {one(f'SELECT COUNT(*) FROM features WHERE recency_days > {d}')} |")
    print(f"| Карточек без услуг | {q['visits_without_services']} |")
    print(f"| Скидка / ноль / выше прайса | {q['lines_discounted']} / {q['lines_zero_amount']} / {q['lines_above_list']} |")
    print(f"| Карантин | {q['quarantine']} |\n")
    print("| Сегмент | Пациентов |")
    print("|---|---|")
    for code, n in con.execute("SELECT segment_code, COUNT(*) FROM segments GROUP BY 1 ORDER BY 2 DESC").fetchall():
        print(f"| {code} | {n} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())