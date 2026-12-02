"""raw → core: очистка, склейка пациентов, справочники услуг и врачей.

Пересборка идемпотентна: visits и visit_services пересоздаются из raw,
а patients, services и doctors только дополняются, чтобы не терять ручные поля
(согласие, дата рождения, себестоимость) и не менять идентификаторы.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

import duckdb
import pandas as pd

from ilfa import config
from ilfa.clean.normalize import Quarantine, clean_file
from ilfa.clean.patient_key import gender_conflicts
from ilfa.db import bulk_insert, many
from ilfa.domain.models import Visit


@dataclass
class CoreReport:
    """Итог пересборки core."""

    visits: int = 0
    lines: int = 0
    patients: int = 0
    quarantined: int = 0
    superseded: int = 0
    gender_conflicts: int = 0


def doctor_code(full_name: str) -> str:
    """Публичный код врача: ФИО в демо не показываем."""
    digest = hashlib.sha256(f"{config.doctor_salt()}|{full_name}".encode()).hexdigest()
    return "D" + digest[:6].upper()


def _next_ids(con: duckdb.DuckDBPyConnection, table: str, column: str, count: int) -> range:
    start = con.execute(f"SELECT COALESCE(MAX({column}), 0) FROM {table}").fetchall()[0][0] + 1
    return range(start, start + count)


def _upsert_patients(con: duckdb.DuckDBPyConnection, visits: list[Visit]) -> dict[str, int]:
    latest: dict[str, Visit] = {}
    gender: dict[str, str] = {}
    for v in sorted(visits, key=lambda x: (x.visit_date, x.visit_id)):
        latest[v.patient_key] = v
        if v.gender:
            gender[v.patient_key] = v.gender
    ids = dict(con.execute("SELECT name_key, patient_id FROM patients").fetchall())
    new_keys = sorted(k for k in latest if k not in ids)
    for key, pid in zip(new_keys, _next_ids(con, "patients", "patient_id", len(new_keys)), strict=True):
        ids[key] = pid
    rows = [{"patient_id": ids[k], "name_key": k, "last_name": latest[k].last_name,
             "first_name": latest[k].first_name, "gender": gender.get(k)} for k in new_keys]
    bulk_insert(con, "patients", pd.DataFrame(rows))
    existing = [(v.last_name, v.first_name, gender.get(k), ids[k]) for k, v in latest.items() if k not in new_keys]
    many(con, "UPDATE patients SET last_name = ?, first_name = ?, gender = ? WHERE patient_id = ?", existing)
    return ids


def _upsert_dict(con: duckdb.DuckDBPyConnection, table: str, id_col: str, key_col: str, names: set[str],
                 extra: dict[str, str] | None = None) -> dict[str, int]:
    ids = dict(con.execute(f"SELECT {key_col}, {id_col} FROM {table}").fetchall())
    new = sorted(n for n in names if n not in ids)
    for name, new_id in zip(new, _next_ids(con, table, id_col, len(new)), strict=True):
        ids[name] = new_id
    rows = [{id_col: ids[n], key_col: n, **({"public_code": doctor_code(n)} if table == "doctors" else {})} for n in new]
    bulk_insert(con, table, pd.DataFrame(rows))
    return ids


def build_core(con: duckdb.DuckDBPyConnection, today: date | None = None) -> CoreReport:
    """Очищает raw и обновляет core. Возвращает счётчики для отчёта о качестве."""
    report = CoreReport()
    raw_visits = con.execute(
        "SELECT * FROM raw_visits QUALIFY row_number() OVER (PARTITION BY number ORDER BY loaded_at DESC, file_hash) = 1"
    ).fetchdf().to_dict("records")
    report.superseded = con.execute("SELECT COUNT(*) FROM raw_visits").fetchall()[0][0] - len(raw_visits)
    by_hash: dict[str, list[dict]] = defaultdict(list)
    for r in con.execute("SELECT * FROM raw_lines ORDER BY file_hash, row_no").fetchdf().to_dict("records"):
        by_hash[r["file_hash"]].append(r)

    visits: list[Visit] = []
    bad: list[Quarantine] = []
    for raw in raw_visits:
        visit, problems = clean_file(raw, by_hash.get(raw["file_hash"], []), today)
        bad += problems
        if visit:
            visits.append(visit)
    report.gender_conflicts = len(gender_conflicts(visits))

    patient_ids = _upsert_patients(con, visits)
    all_lines = [ln for v in visits for ln in v.lines]
    doctor_ids = _upsert_dict(con, "doctors", "doctor_id", "full_name", {ln.doctor for ln in all_lines if ln.doctor})
    service_ids = _upsert_dict(con, "services", "service_id", "name_norm", {ln.service_name for ln in all_lines})

    visit_rows = [{"visit_id": v.visit_id, "patient_id": patient_ids[v.patient_key], "visit_date": v.visit_date,
                   "plan_mentioned": v.plan_mentioned, "has_services": v.has_services,
                   "source_file": v.source_file, "file_hash": v.file_hash} for v in visits]
    line_rows = [{"visit_id": v.visit_id, "line_no": ln.line_no, "service_id": service_ids[ln.service_name],
                  "doctor_id": doctor_ids.get(ln.doctor), "qty": str(ln.qty), "price": str(ln.price),
                  "amount": str(ln.amount)} for v in visits for ln in v.lines]

    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM visit_services")
        con.execute("DELETE FROM visits")
        con.execute("DELETE FROM quarantine")
        bulk_insert(con, "visits", pd.DataFrame(visit_rows))
        bulk_insert(con, "visit_services", pd.DataFrame(line_rows),
                    "visit_id, line_no, service_id, doctor_id, CAST(qty AS DECIMAL(12,3)), "
                    "CAST(price AS DECIMAL(12,2)), CAST(amount AS DECIMAL(12,2))")
        bulk_insert(con, "quarantine", pd.DataFrame([b.__dict__ for b in bad]))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

    if bad:
        config.quarantine_dir().mkdir(parents=True, exist_ok=True)
        pd.DataFrame([b.__dict__ for b in bad]).to_csv(config.quarantine_dir() / "quarantine.csv", index=False)
    report.visits, report.lines = len(visits), len(line_rows)
    report.patients, report.quarantined = len(patient_ids), len(bad)
    return report
