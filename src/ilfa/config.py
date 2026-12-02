"""Пути и константы прототипа.

Пороги сегментов, правила и тексты офферов здесь не живут: они в
`recommendations/rules.yaml`. Пути читаются из окружения при каждом вызове,
чтобы тесты могли подменять их.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

load_dotenv()

ROOT = Path(os.getenv("ILFA_ROOT") or Path(__file__).resolve().parents[2])
PACKAGE_DIR = Path(__file__).resolve().parent
RULES_PATH = PACKAGE_DIR / "recommendations" / "rules.yaml"
TEMPLATES_DIR = PACKAGE_DIR / "recommendations" / "templates"
SCHEMA_SQL = PACKAGE_DIR / "db" / "schema.sql"
MARTS_SQL = PACKAGE_DIR / "db" / "marts.sql"

# Ожидаемая структура выгрузки. Незнакомая шапка останавливает загрузку файла.
HEADER_LABELS = ("№", "Дата визита", "Фамилия", "Имя", "Пол", "Комментарий")
TABLE_HEADER = ("Наименование", "Врач", "Количество", "Цена", "Сумма")
DATE_FORMAT = "%d.%m.%Y"
BATCH_FILES = 500  # сколько файлов писать в базу одной транзакцией

# Кто что видит в API. Имена пациентов — только у администратора.
ROLE_ACCESS = {
    "admin": {"patients", "patient_card", "segments", "recommendations", "events", "analytics", "names"},
    "doctor": {"patients", "patient_card", "segments"},
    "marketer": {"segments", "recommendations", "analytics"},
    "analyst": {"segments", "analytics", "patients"},
    "head": {"segments", "analytics"},
}
MAX_LIMIT = 200
DEFAULT_LIMIT = 50


def db_path() -> Path:
    """Файл DuckDB."""
    return Path(os.getenv("ILFA_DB") or ROOT / "data" / "ilfa.duckdb")


def inbox_dir() -> Path:
    """Папка, куда администратор кладёт выгрузку."""
    return Path(os.getenv("ILFA_INBOX") or ROOT / "data" / "inbox")


def sample_dir() -> Path:
    """Папка с синтетическими файлами."""
    return ROOT / "data" / "sample"


def quarantine_dir() -> Path:
    """Куда выгружается отчёт карантина."""
    return Path(os.getenv("ILFA_QUARANTINE") or ROOT / "data" / "quarantine")


def api_token() -> str:
    """Общий токен API. Пустой токен = API закрыт."""
    return os.getenv("ILFA_API_TOKEN", "")


def doctor_salt() -> str:
    """Соль для кодов врачей в демо."""
    return os.getenv("ILFA_DOCTOR_SALT", "ilfa-demo-salt")


@lru_cache(maxsize=1)
def load_rules() -> dict:
    """Правила сегментов, рекомендаций и допущения LTV из rules.yaml."""
    with RULES_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)
