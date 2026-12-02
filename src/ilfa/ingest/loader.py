"""Обход inbox, пропуск уже загруженных файлов по хешу, запись в raw."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from ilfa import config
from ilfa.db import bulk_insert, many
from ilfa.ingest.xls_reader import RawFile, UnknownLayout, UnreadableFile, file_hash, read_xls


@dataclass
class IngestReport:
    """Итог загрузки: сколько файлов найдено, загружено, пропущено, отклонено."""

    total: int = 0
    loaded: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def _text(value: object) -> str:
    """Значение ячейки как текст; целые числа без «.0»."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _plan_mentioned(comment: object) -> bool:
    """Упомянут ли план лечения в комментарии. Сам текст дальше не хранится."""
    words = config.load_rules()["ingest"]["plan_keywords"]
    text = str(comment).lower()
    return any(w in text for w in words)


def _flush(con: duckdb.DuckDBPyConnection, files: list[RawFile], failed: list[tuple[str, str, str]]) -> None:
    """Пишет пачку файлов одной транзакцией."""
    now = datetime.now()
    visits, lines, imports = [], [], []
    for raw in files:
        h = raw.header
        visits.append({
            "file_hash": raw.file_hash, "file_name": raw.file_name, "number": _text(h["№"]),
            "date_raw": _text(h["Дата визита"]), "last_name": _text(h["Фамилия"]),
            "first_name": _text(h["Имя"]), "gender_raw": _text(h["Пол"]),
            "plan_mentioned": _plan_mentioned(h["Комментарий"]), "loaded_at": now,
        })
        imports.append((raw.file_hash, raw.file_name, "loaded", None, now))
        lines += [{
            "file_hash": raw.file_hash, "row_no": x.row_no, "name": _text(x.name), "doctor": _text(x.doctor),
            "qty": _text(x.qty), "price": _text(x.price), "amount": _text(x.amount),
        } for x in raw.lines]
    imports += [(fh, fn, "error", err, now) for fh, fn, err in failed]

    con.execute("BEGIN")
    try:
        hashes = [x[0] for x in imports]
        for table in ("raw_lines", "raw_visits", "import_files"):
            con.execute(f"DELETE FROM {table} WHERE file_hash IN (SELECT UNNEST(?))", [hashes])
        bulk_insert(con, "raw_visits", pd.DataFrame(visits))
        bulk_insert(con, "raw_lines", pd.DataFrame(lines))
        many(con, "INSERT INTO import_files VALUES (?, ?, ?, ?, ?)", imports)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def ingest(con: duckdb.DuckDBPyConnection, inbox: Path | None = None) -> IngestReport:
    """Загружает новые файлы из inbox в raw.

    Файл с уже загруженным хешем пропускается, поэтому повторный запуск ничего не меняет.
    Файл с ошибкой записывается в import_files со статусом error и повторяется при следующем запуске.
    """
    inbox = inbox or config.inbox_dir()
    report = IngestReport()
    done = {r[0] for r in con.execute("SELECT file_hash FROM import_files WHERE status = 'loaded'").fetchall()}
    batch: list[RawFile] = []
    failed: list[tuple[str, str, str]] = []
    seen: set[str] = set()

    for path in sorted(p for p in inbox.rglob("*") if p.is_file() and p.suffix.lower() == ".xls"):
        report.total += 1
        h = None
        try:
            h = file_hash(path)
            if h in done or h in seen:
                report.skipped += 1
                continue
            raw = read_xls(path)
        except (UnreadableFile, UnknownLayout, OSError) as exc:
            report.failed += 1
            msg = f"{path.name}: {exc}"
            report.errors.append(msg)
            failed.append((h or path.name, path.name, str(exc)[:500]))
            continue
        seen.add(h)
        batch.append(raw)
        report.loaded += 1
        if len(batch) >= config.BATCH_FILES:
            _flush(con, batch, failed)
            batch, failed = [], []
    if batch or failed:
        _flush(con, batch, failed)
    return report
