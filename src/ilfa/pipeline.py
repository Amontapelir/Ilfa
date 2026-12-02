"""Оркестрация шагов: ingest → core → признаки → сегменты → LTV → рекомендации."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import duckdb
import pandas as pd

from ilfa import config
from ilfa.clean.core import CoreReport, build_core
from ilfa.db import bulk_insert
from ilfa.features.build import build_features, default_as_of, refresh_tags
from ilfa.ltv.calc import avg_check, ltv_fact, ltv_forecast
from ilfa.recommendations.engine import Context, choose
from ilfa.segmentation.rules import evaluate_segments

CONTACT_EVENTS = ("contacted", "no_answer", "call_later", "booked", "declined")
REPLACEABLE_STATUSES = ("new", "hold_no_consent")


def fetch_dicts(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> list[dict]:
    """Строки запроса словарями. Пустые значения остаются None, деньги — Decimal."""
    cur = con.execute(sql, params or [])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def run_build(con: duckdb.DuckDBPyConnection, as_of: date | None = None, today: date | None = None) -> tuple[CoreReport, date]:
    """Пересобирает core, признаки, сегменты, LTV и витрины. Возвращает отчёт и дату расчёта."""
    rules = config.load_rules()
    report = build_core(con, today)
    refresh_tags(con, rules)
    as_of = as_of or default_as_of(con)
    build_features(con, as_of, rules)

    feats = fetch_dicts(con, "SELECT * FROM features ORDER BY patient_id")
    seg_rows = []
    for f in feats:
        for hit in evaluate_segments(f, rules["segments"], rules["field_labels"]):
            seg_rows.append({"patient_id": f["patient_id"], "segment_code": hit.code,
                             "calculated_at": as_of, "reason": hit.reason})
    con.execute("DELETE FROM segments")
    bulk_insert(con, "segments", pd.DataFrame(seg_rows))

    ltv_cfg = rules["ltv"]
    horizon, margin = Decimal(str(ltv_cfg["horizon_years"])), Decimal(str(ltv_cfg["margin"]))
    ltv_rows = []
    for f in feats:
        revenue = ltv_fact([f["monetary"]])
        check = avg_check(revenue, f["paid_days"])
        forecast = ltv_forecast(check, f["paid_days"], ltv_cfg["observation_months"], horizon, margin)
        ltv_rows.append({"patient_id": f["patient_id"], "as_of_date": as_of, "revenue_observed": str(revenue),
                         "visit_days": f["visit_days"], "avg_check": None if check is None else str(check),
                         "ltv_forecast": str(forecast)})
    con.execute("DELETE FROM ltv WHERE as_of_date = ?", [as_of])
    bulk_insert(con, "ltv", pd.DataFrame(ltv_rows),
                "patient_id, as_of_date, CAST(revenue_observed AS DECIMAL(14,2)), visit_days, "
                "CAST(avg_check AS DECIMAL(12,2)), CAST(ltv_forecast AS DECIMAL(14,2))")
    con.execute(config.MARTS_SQL.read_text(encoding="utf-8"))
    return report, as_of


def run_recommend(con: duckdb.DuckDBPyConnection, demo_consent: bool = False) -> dict[str, int]:
    """Строит рекомендации. `demo_consent` считает согласие данным для всех: только для демо на синтетике."""
    rules = config.load_rules()
    feats = fetch_dicts(con, "SELECT * FROM features ORDER BY patient_id")
    if not feats:
        return {"created": 0}
    as_of = feats[0]["as_of"]
    patients = {r["patient_id"]: r for r in fetch_dicts(con, "SELECT * FROM patients")}
    codes: dict[int, list[str]] = {}
    for pid, code in con.execute("SELECT patient_id, segment_code FROM segments ORDER BY patient_id, segment_code").fetchall():
        codes.setdefault(pid, []).append(code)
    marks = ", ".join("?" for _ in CONTACT_EVENTS)
    last_contact = dict(con.execute(
        f"SELECT patient_id, CAST(MAX(event_at) AS DATE) FROM campaign_events WHERE event_type IN ({marks}) GROUP BY 1",
        list(CONTACT_EVENTS)).fetchall())

    con.execute(f"DELETE FROM recommendations WHERE status IN ({', '.join('?' for _ in REPLACEABLE_STATUSES)})",
                list(REPLACEABLE_STATUSES))
    next_id = con.execute("SELECT COALESCE(MAX(rec_id), 0) + 1 FROM recommendations").fetchall()[0][0]
    rows = []
    for f in feats:
        p = patients[f["patient_id"]]
        row = dict(f, **{f"in_{c}": True for c in codes.get(f["patient_id"], [])})
        contact = last_contact.get(f["patient_id"])
        ctx = Context(f["patient_id"], p["first_name"], demo_consent or bool(p["consent_marketing"]),
                      bool(p["do_not_contact"]), None if contact is None else max((as_of - contact).days, 0), as_of)
        rec = choose(row, ctx, rules)
        if rec:
            rows.append({"rec_id": next_id + len(rows), **rec.model_dump(), "created_at": pd.Timestamp.now()})
    bulk_insert(con, "recommendations", pd.DataFrame(rows))
    return {"created": len(rows)}


def quality_report(con: duckdb.DuckDBPyConnection) -> dict:
    """Отчёт о качестве: файлы, карточки, карантин, пропуски."""
    one = lambda sql: con.execute(sql).fetchall()[0][0]  # noqa: E731
    return {
        "files_loaded": one("SELECT COUNT(*) FROM import_files WHERE status = 'loaded'"),
        "files_failed": one("SELECT COUNT(*) FROM import_files WHERE status = 'error'"),
        "visits": one("SELECT COUNT(*) FROM visits"),
        "visits_without_services": one("SELECT COUNT(*) FROM visits WHERE NOT has_services"),
        "patients": one("SELECT COUNT(*) FROM patients"),
        "patients_gender_unknown": one("SELECT COUNT(*) FROM patients WHERE gender IS NULL"),
        "service_lines": one("SELECT COUNT(*) FROM visit_services"),
        "lines_zero_amount": one("SELECT COUNT(*) FROM visit_services WHERE amount = 0"),
        "lines_discounted": one("SELECT COUNT(*) FROM visit_services WHERE amount > 0 AND amount < qty * price"),
        "lines_above_list": one("SELECT COUNT(*) FROM visit_services WHERE amount > qty * price"),
        "revenue_amount": str(one("SELECT COALESCE(SUM(amount), 0) FROM visit_services")),
        "revenue_list": str(one("SELECT CAST(COALESCE(SUM(qty * price), 0) AS DECIMAL(16,2)) FROM visit_services")),
        "quarantine": [{"reason": r, "field": f, "count": c} for r, f, c in con.execute(
            "SELECT reason, field, COUNT(*) FROM quarantine GROUP BY 1, 2 ORDER BY 3 DESC, 1").fetchall()],
        "first_visit": str(one("SELECT MIN(visit_date) FROM visits")),
        "last_visit": str(one("SELECT MAX(visit_date) FROM visits")),
    }
