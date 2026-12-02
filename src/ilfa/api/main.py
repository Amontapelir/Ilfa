"""FastAPI: пациенты, сегменты, рекомендации, аналитика, отметки контактов.

Правила доступа: см. ROLE_ACCESS в config.py. Имена пациентов видит только администратор.
Комментарии из карточек в API не отдаются: они не хранятся. Коды врачей вместо ФИО.
Деньги в ответах — строки, чтобы не терять копейки.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from ilfa import config
from ilfa.api.deps import get_con, require
from ilfa.pipeline import fetch_dicts, quality_report

app = FastAPI(title="Ильфа: маркетинг, который помнит каждого пациента", version="0.1.0")

Con = duckdb.DuckDBPyConnection
Limit = Query(config.DEFAULT_LIMIT, ge=1, le=config.MAX_LIMIT, description=f"не больше {config.MAX_LIMIT}")
Offset = Query(0, ge=0)


def clean(value: Any) -> Any:
    """Decimal → строка, остальное как есть; рекурсивно."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [clean(v) for v in value]
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


def mask_name(message: str, first_name: str) -> str:
    """Заменяет имя пациента в тексте оффера на {Имя} для ролей без доступа к именам."""
    name = first_name.strip()
    return message.replace(name[:1].upper() + name[1:], "{Имя}") if name else message


def page(items: list[dict], total: int, limit: int, offset: int) -> dict:
    """Единый вид постраничного ответа: total — всего в базе, не на странице."""
    return {"total": total, "limit": limit, "offset": offset, "items": clean(items)}


@app.get("/health")
def health() -> dict:
    """Проверка живости без доступа к данным."""
    return {"status": "ok"}


@app.get("/patients")
def patients(limit: int = Limit, offset: int = Offset, segment: str | None = None,
             role: str = Depends(require("patients")), con: Con = Depends(get_con)) -> dict:
    """Список пациентов по убыванию выручки. Фильтр `segment` — код сегмента."""
    names = "names" in config.ROLE_ACCESS[role]
    where = "WHERE p.patient_id IN (SELECT patient_id FROM segments WHERE segment_code = ?)" if segment else ""
    args = [segment] if segment else []
    total = con.execute(f"SELECT COUNT(*) FROM patients p JOIN features f USING (patient_id) {where}", args).fetchall()[0][0]
    items = fetch_dicts(con, f"""
        SELECT p.patient_id, p.gender, f.monetary, f.recency_days, f.visit_days, f.avg_check,
               (SELECT list(segment_code ORDER BY segment_code) FROM segments s WHERE s.patient_id = p.patient_id) AS segments
               {', p.last_name, p.first_name' if names else ''}
        FROM patients p JOIN features f USING (patient_id) {where}
        ORDER BY f.monetary DESC, p.patient_id LIMIT ? OFFSET ?""", [*args, limit, offset])
    return page(items, total, limit, offset)


@app.get("/patients/{patient_id}")
def patient_card(patient_id: int, role: str = Depends(require("patient_card")), con: Con = Depends(get_con)) -> dict:
    """Patient 360: признаки, сегменты с объяснением, LTV, визиты и рекомендация."""
    names = "names" in config.ROLE_ACCESS[role]
    rows = fetch_dicts(con, "SELECT * FROM patients WHERE patient_id = ?", [patient_id])
    if not rows:
        raise HTTPException(404, "Пациент не найден")
    patient = rows[0]
    first_name = patient["first_name"]
    if not names:
        patient.pop("last_name"), patient.pop("first_name"), patient.pop("name_key")
    visits = fetch_dicts(con, """
        SELECT visit_id, visit_date, has_services FROM visits WHERE patient_id = ? ORDER BY visit_date DESC, visit_id DESC""",
                         [patient_id])
    rec = (fetch_dicts(con, "SELECT * FROM recommendations WHERE patient_id = ? ORDER BY rec_id DESC LIMIT 1", [patient_id])
           or [None])[0]
    if rec and "recommendations" not in config.ROLE_ACCESS[role]:
        rec = None
    if rec and not names:
        rec["message"] = mask_name(rec["message"], first_name)
    for v in visits:
        v["lines"] = fetch_dicts(con, """
            SELECT vs.line_no, s.name_norm AS service, d.public_code AS doctor, vs.qty, vs.price, vs.amount
            FROM visit_services vs JOIN services s USING (service_id) LEFT JOIN doctors d USING (doctor_id)
            WHERE vs.visit_id = ? ORDER BY vs.line_no""", [v["visit_id"]])
    return clean({
        "patient": patient,
        "features": (fetch_dicts(con, "SELECT * FROM features WHERE patient_id = ?", [patient_id]) or [None])[0],
        "segments": fetch_dicts(con, "SELECT segment_code, reason FROM segments WHERE patient_id = ? ORDER BY segment_code",
                                [patient_id]),
        "ltv": (fetch_dicts(con, "SELECT * FROM ltv WHERE patient_id = ? ORDER BY as_of_date DESC LIMIT 1", [patient_id])
                or [None])[0],
        "visits": visits,
        "recommendation": rec,
    })


@app.get("/segments")
def segments(_: str = Depends(require("segments")), con: Con = Depends(get_con)) -> dict:
    """Сегменты и их размер (в том числе пустые: их данные пока не заполнены)."""
    total = con.execute("SELECT COUNT(*) FROM features").fetchall()[0][0]
    sizes = dict(con.execute("SELECT segment_code, COUNT(*) FROM segments GROUP BY 1").fetchall())
    items = [{"code": code, "title": spec["title"], "size": sizes.get(code, 0),
              "share": round(sizes.get(code, 0) / total, 4) if total else None}
             for code, spec in config.load_rules()["segments"].items()]
    return {"total_patients": total, "items": items}


@app.get("/recommendations")
def recommendations(status: str = "new", group: str = "test", limit: int = Limit, offset: int = Offset,
                    role: str = Depends(require("recommendations")), con: Con = Depends(get_con)) -> dict:
    """Очередь задач. По умолчанию — новые рекомендации тестовой группы (контрольной не звоним)."""
    where, args = "WHERE r.status = ? AND r.pilot_group = ?", [status, group]
    total = con.execute(f"SELECT COUNT(*) FROM recommendations r {where}", args).fetchall()[0][0]
    items = fetch_dicts(con, f"""
        SELECT r.rec_id, r.patient_id, r.rule_code, r.priority, r.due_date, r.message, r.explanation,
               r.status, r.pilot_group, p.first_name
        FROM recommendations r JOIN patients p USING (patient_id) {where}
        ORDER BY r.priority, r.patient_id LIMIT ? OFFSET ?""", [*args, limit, offset])
    for it in items:
        first = it.pop("first_name")
        if "names" not in config.ROLE_ACCESS[role]:
            it["message"] = mask_name(it["message"], first)
    return page(items, total, limit, offset)


@app.get("/analytics/ltv")
def analytics_ltv(_: str = Depends(require("analytics")), con: Con = Depends(get_con)) -> dict:
    """Распределение LTV: факт за период и прогноз (допущение)."""
    row = fetch_dicts(con, """
        WITH last AS (SELECT MAX(as_of_date) AS d FROM ltv)
        SELECT (SELECT d FROM last) AS as_of, COUNT(*) AS patients,
               COUNT(*) FILTER (WHERE revenue_observed > 0) AS paying,
               SUM(revenue_observed) AS revenue_total,
               AVG(revenue_observed) FILTER (WHERE revenue_observed > 0)::DECIMAL(14,2) AS mean_paying,
               quantile_cont(revenue_observed, 0.5) FILTER (WHERE revenue_observed > 0)::DECIMAL(14,2) AS median_paying,
               quantile_cont(revenue_observed, 0.9) FILTER (WHERE revenue_observed > 0)::DECIMAL(14,2) AS p90_paying,
               SUM(ltv_forecast) AS forecast_total
        FROM ltv WHERE as_of_date = (SELECT d FROM last)""")[0]
    buckets = fetch_dicts(con, """
        SELECT CASE WHEN revenue_observed = 0 THEN '0' WHEN revenue_observed < 10000 THEN '<10 тыс.'
                    WHEN revenue_observed < 50000 THEN '10-50 тыс.' WHEN revenue_observed < 200000 THEN '50-200 тыс.'
                    ELSE '200 тыс.+' END AS bucket, COUNT(*) AS patients
        FROM ltv WHERE as_of_date = (SELECT MAX(as_of_date) FROM ltv) GROUP BY 1 ORDER BY MIN(revenue_observed)""")
    assumptions = config.load_rules()["ltv"]
    return clean({**row, "buckets": buckets, "forecast_assumptions": assumptions,
                  "note": "Прогноз — допущение: горизонт и маржа заданы в rules.yaml, история всего 12 месяцев."})


@app.get("/analytics/services")
def analytics_services(limit: int = Limit, offset: int = Offset, _: str = Depends(require("analytics")),
                       con: Con = Depends(get_con)) -> dict:
    """Услуги по убыванию выручки. Маржа заполнена только там, где известна себестоимость."""
    total = con.execute("SELECT COUNT(*) FROM v_services").fetchall()[0][0]
    items = fetch_dicts(con, "SELECT * FROM v_services ORDER BY revenue DESC, name LIMIT ? OFFSET ?", [limit, offset])
    return page(items, total, limit, offset)


@app.get("/analytics/overview")
def analytics_overview(_: str = Depends(require("analytics")), con: Con = Depends(get_con)) -> dict:
    """Сводка для дашборда: выручка по месяцам, концентрация, давность визитов."""
    return clean({
        "monthly": fetch_dicts(con, "SELECT * FROM v_monthly ORDER BY month"),
        "concentration": fetch_dicts(con, "SELECT * FROM v_concentration ORDER BY quintile"),
        "recency": fetch_dicts(
            con, "SELECT bucket, patients FROM v_recency ORDER BY bucket"),
        "totals": fetch_dicts(con, """
            SELECT COUNT(*) AS patients, SUM(monetary) AS revenue, MAX(as_of) AS as_of FROM features""")[0],
    })


@app.get("/analytics/quality")
def analytics_quality(_: str = Depends(require("analytics")), con: Con = Depends(get_con)) -> dict:
    """Отчёт о качестве данных: файлы, пропуски, карантин."""
    return clean(quality_report(con))


class EventIn(BaseModel):
    """Отметка результата контакта."""

    event_type: Literal["contacted", "no_answer", "call_later", "booked", "declined", "visit_paid"]
    campaign: str = Field("default", max_length=60)
    cost: Decimal = Field(Decimal("0"), ge=0, max_digits=12, decimal_places=2)


@app.post("/recommendations/{rec_id}/events", status_code=201)
def add_event(rec_id: int, body: EventIn, _: str = Depends(require("events")), con: Con = Depends(get_con)) -> dict:
    """Фиксирует результат контакта. Отказ ставит пациенту `do_not_contact`."""
    recs = fetch_dicts(con, "SELECT rec_id, patient_id, pilot_group FROM recommendations WHERE rec_id = ?", [rec_id])
    if not recs:
        raise HTTPException(404, "Рекомендация не найдена")
    rec = recs[0]
    if rec["pilot_group"] == "control" and body.event_type != "visit_paid":
        raise HTTPException(409, "Пациент в контрольной группе: связываться нельзя")
    event_id = con.execute("SELECT COALESCE(MAX(event_id), 0) + 1 FROM campaign_events").fetchall()[0][0]
    con.execute("BEGIN")
    try:
        con.execute("INSERT INTO campaign_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
            event_id, rec_id, rec["patient_id"], body.campaign, rec["pilot_group"], body.event_type,
            datetime.now(), body.cost])
        con.execute("UPDATE recommendations SET status = ? WHERE rec_id = ?", [body.event_type, rec_id])
        if body.event_type == "declined":
            con.execute("UPDATE patients SET do_not_contact = TRUE WHERE patient_id = ?", [rec["patient_id"]])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"event_id": event_id, "rec_id": rec_id, "event_type": body.event_type}
