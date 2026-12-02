"""Подключение к DuckDB и инициализация схемы."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from ilfa import config


def connect(path: Path | None = None) -> duckdb.DuckDBPyConnection:
    """Открывает базу и создаёт таблицы, если их ещё нет."""
    path = path or config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute(config.SCHEMA_SQL.read_text(encoding="utf-8"))
    return con


def many(con: duckdb.DuckDBPyConnection, sql: str, rows: list) -> None:
    """executemany, который спокойно принимает пустой список."""
    if rows:
        con.executemany(sql, rows)


def bulk_insert(con: duckdb.DuckDBPyConnection, table: str, df: pd.DataFrame, select: str | None = None) -> None:
    """Пакетная вставка DataFrame. `select` задаёт приведение типов, например деньги из строк."""
    if df.empty:
        return
    cols = ", ".join(df.columns)
    con.register("_bulk", df)
    try:
        con.execute(f"INSERT INTO {table} ({cols}) SELECT {select or cols} FROM _bulk")
    finally:
        con.unregister("_bulk")
