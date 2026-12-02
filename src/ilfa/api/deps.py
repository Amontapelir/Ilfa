"""Зависимости API: подключение к DuckDB и проверка роли."""
from __future__ import annotations

import secrets
import threading
from collections.abc import Callable, Iterator

import duckdb
from fastapi import Depends, Header, HTTPException

from ilfa import config

_LOCK = threading.Lock()  # DuckDB-файл открывает один запрос за раз


def get_con() -> Iterator[duckdb.DuckDBPyConnection]:
    """Открывает базу на время запроса. Нет файла — 503 с подсказкой."""
    path = config.db_path()
    if not path.exists():
        raise HTTPException(503, "База не создана: выполните `ilfa demo` или `ilfa ingest` и `ilfa build`")
    with _LOCK:
        con = duckdb.connect(str(path))
        try:
            yield con
        finally:
            con.close()


def current_role(x_role: str = Header(..., description="admin | doctor | marketer | analyst | head"),
                 x_token: str = Header(..., description="общий токен API")) -> str:
    """Роль из заголовка. Токен не задан в окружении — API закрыт (503)."""
    expected = config.api_token()
    if not expected:
        raise HTTPException(503, "ILFA_API_TOKEN не задан: API закрыт")
    if not secrets.compare_digest(x_token.encode(), expected.encode()):
        raise HTTPException(401, "Неверный токен")
    if x_role not in config.ROLE_ACCESS:
        raise HTTPException(403, f"Неизвестная роль: {x_role}")
    return x_role


def require(permission: str) -> Callable[[str], str]:
    """Зависимость: роль должна иметь право permission."""
    def check(role: str = Depends(current_role)) -> str:
        if permission not in config.ROLE_ACCESS[role]:
            raise HTTPException(403, f"Роли {role} недоступно: {permission}")
        return role
    return check
