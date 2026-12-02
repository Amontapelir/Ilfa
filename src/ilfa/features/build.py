"""Признаки пациента: давность, частота, выручка, средний чек, имплант, гигиена, незавершённое лечение.

Признаки считаются на дату `as_of` (по умолчанию — последний визит в данных).
Теги услуг берутся из rules.yaml по подстрокам в названии.
"""
from __future__ import annotations

from datetime import date

import duckdb
import pandas as pd

from ilfa import config
from ilfa.db import bulk_insert, many


def service_tag_list(name: str, rules: dict) -> list[str]:
    """Теги услуги по ключевым словам из rules.yaml."""
    low = name.lower()
    return [tag for tag, words in rules["service_tags"].items() if any(w in low for w in words)]


def refresh_tags(con: duckdb.DuckDBPyConnection, rules: dict | None = None) -> None:
    """Пересчитывает service_tags и категорию каждой услуги."""
    rules = rules or config.load_rules()
    rows, cats = [], []
    for sid, name in con.execute("SELECT service_id, name_norm FROM services ORDER BY service_id").fetchall():
        tags = service_tag_list(name, rules)
        rows += [{"service_id": sid, "tag": t} for t in tags]
        cats.append((next((c for c in rules["category_order"] if c in tags), "other"), sid))
    con.execute("DELETE FROM service_tags")
    bulk_insert(con, "service_tags", pd.DataFrame(rows))
    many(con, "UPDATE services SET category = ? WHERE service_id = ?", cats)


def default_as_of(con: duckdb.DuckDBPyConnection) -> date:
    """Дата расчёта: последний визит в данных."""
    value = con.execute("SELECT MAX(visit_date) FROM visits").fetchall()[0][0]
    if value is None:
        raise RuntimeError("в базе нет визитов: сначала ilfa ingest и ilfa build")
    return value


def _quoted(items: list[str]) -> str:
    return ", ".join("'" + str(x).replace("'", "''") + "'" for x in items)


def build_features(con: duckdb.DuckDBPyConnection, as_of: date, rules: dict | None = None) -> None:
    """Создаёт таблицу features: одна строка на пациента."""
    rules = rules or config.load_rules()
    cfg = rules["features"]
    crown_days = int(cfg["unfinished"]["implant_without_crown_days"])
    plan_days = int(cfg["unfinished"]["plan_mentioned_min_recency_days"])
    basic = _quoted(cfg["only_hygiene_allowed_tags"])
    d = f"DATE '{as_of.isoformat()}'"
    con.execute(f"""
    CREATE OR REPLACE TABLE features AS
    WITH days AS (
        SELECT patient_id, COUNT(DISTINCT visit_date) AS visit_days,
               MIN(visit_date) AS first_visit, MAX(visit_date) AS last_visit
        FROM visits WHERE visit_date <= {d} GROUP BY patient_id),
    money AS (
        SELECT vi.patient_id, SUM(vs.amount) AS monetary, COUNT(*) AS services_count,
               COUNT(DISTINCT CASE WHEN vs.amount > 0 THEN vi.visit_date END) AS paid_days
        FROM visits vi JOIN visit_services vs USING (visit_id) WHERE vi.visit_date <= {d} GROUP BY vi.patient_id),
    tagged AS (
        SELECT vi.patient_id, t.tag, MAX(vi.visit_date) AS last_d
        FROM visits vi JOIN visit_services vs USING (visit_id) JOIN service_tags t USING (service_id)
        WHERE vi.visit_date <= {d} GROUP BY vi.patient_id, t.tag),
    tg AS (
        SELECT patient_id,
               MAX(last_d) FILTER (WHERE tag = 'implant_install') AS implant_date,
               MAX(last_d) FILTER (WHERE tag = 'crown_on_implant') AS crown_date,
               MAX(last_d) FILTER (WHERE tag = 'hygiene') AS last_hygiene,
               BOOL_OR(tag = 'caries') AS had_caries,
               BOOL_OR(tag = 'child') AS had_child_service
        FROM tagged GROUP BY patient_id),
    non_basic AS (
        SELECT vi.patient_id, COUNT(*) AS n
        FROM visits vi JOIN visit_services vs USING (visit_id)
        WHERE vs.service_id NOT IN (SELECT service_id FROM service_tags WHERE tag IN ({basic}))
        GROUP BY vi.patient_id),
    plan AS (
        SELECT vi.patient_id, BOOL_OR(vi.plan_mentioned) AS plan_last
        FROM visits vi JOIN days ON days.patient_id = vi.patient_id AND vi.visit_date = days.last_visit
        GROUP BY vi.patient_id),
    base AS (
        SELECT p.patient_id, {d} AS as_of,
               date_diff('day', days.last_visit, {d}) AS recency_days,
               days.visit_days, COALESCE(money.paid_days, 0) AS paid_days,
               COALESCE(money.monetary, 0)::DECIMAL(14,2) AS monetary,
               CASE WHEN money.paid_days > 0 THEN (money.monetary / money.paid_days)::DECIMAL(12,2) END AS avg_check,
               COALESCE(money.services_count, 0) AS services_count,
               days.first_visit, days.last_visit,
               tg.implant_date IS NOT NULL AS had_implant, tg.implant_date,
               date_diff('day', tg.implant_date, {d}) AS implant_age_days,
               tg.last_hygiene IS NOT NULL AS had_hygiene, tg.last_hygiene,
               date_diff('day', tg.last_hygiene, {d}) AS days_since_hygiene,
               COALESCE(tg.last_hygiene > tg.implant_date, FALSE) AS hygiene_after_implant,
               COALESCE(tg.had_caries, FALSE) AS had_caries,
               COALESCE(tg.had_child_service, FALSE) AS had_child_service,
               (COALESCE(money.services_count, 0) > 0 AND COALESCE(non_basic.n, 0) = 0) AS only_hygiene,
               COALESCE(
                   (tg.implant_date IS NOT NULL AND (tg.crown_date IS NULL OR tg.crown_date < tg.implant_date)
                    AND date_diff('day', tg.implant_date, {d}) > {crown_days})
                   OR (COALESCE(plan.plan_last, FALSE) AND date_diff('day', days.last_visit, {d}) >= {plan_days}),
                   FALSE) AS unfinished_flag,
               CASE WHEN p.birth_date IS NOT NULL THEN date_diff('year', p.birth_date, {d}) END AS age_years,
               p.is_young_mother
        FROM patients p
        JOIN days USING (patient_id)
        LEFT JOIN money USING (patient_id) LEFT JOIN tg USING (patient_id)
        LEFT JOIN non_basic USING (patient_id) LEFT JOIN plan USING (patient_id))
    SELECT base.*,
           CASE WHEN monetary > 0 THEN percent_rank() OVER (PARTITION BY (monetary > 0) ORDER BY monetary) END AS monetary_pct
    FROM base
    """)
