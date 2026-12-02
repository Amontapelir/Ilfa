"""Чтение одной карточки визита из .xls через xlrd.

Структура не зашита по номерам строк: ищем подписи в первой колонке и строку
шапки таблицы услуг. Незнакомая структура — исключение UnknownLayout с описанием
шапки (без персональных данных).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import xlrd

from ilfa import config


class UnreadableFile(Exception):
    """Файл не открылся как .xls."""


class UnknownLayout(Exception):
    """Шапка не совпадает с ожидаемой."""


@dataclass
class RawLine:
    """Строка таблицы услуг: значения ячеек как в файле."""

    row_no: int
    name: object
    doctor: object
    qty: object
    price: object
    amount: object


@dataclass
class RawFile:
    """Содержимое файла: реквизиты шапки, строки услуг и метаданные."""

    file_name: str
    file_hash: str
    header: dict[str, object]
    lines: list[RawLine] = field(default_factory=list)


def file_hash(path: Path) -> str:
    """SHA-256 содержимого файла: по нему решаем, загружали ли мы его раньше."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_xls(path: Path) -> RawFile:
    """Читает файл визита. Исключения: UnreadableFile, UnknownLayout."""
    try:
        book = xlrd.open_workbook(str(path))
    except Exception as exc:  # xlrd бросает XLRDError, struct.error, CompDocError и др.
        raise UnreadableFile(f"{type(exc).__name__}: {exc}") from exc
    if book.nsheets < 1:
        raise UnknownLayout("в книге нет листов")
    sheet = book.sheet_by_index(0)

    header: dict[str, object] = {}
    table_row = None
    for r in range(sheet.nrows):
        label = str(sheet.cell_value(r, 0)).strip()
        if label == config.TABLE_HEADER[0]:
            table_row = r
            break
        if label and sheet.ncols > 1:
            header[label] = sheet.cell_value(r, 1)
    if table_row is None:
        raise UnknownLayout("не найдена строка шапки таблицы услуг")

    got = tuple(str(sheet.cell_value(table_row, c)).strip() if c < sheet.ncols else "" for c in range(5))
    if got != config.TABLE_HEADER:
        raise UnknownLayout(f"шапка таблицы: ожидалось {config.TABLE_HEADER}, получено {got}")
    missing = [x for x in config.HEADER_LABELS if x not in header]
    if missing:
        raise UnknownLayout(f"нет полей шапки: {missing}")

    lines = []
    for r in range(table_row + 1, sheet.nrows):
        cells = [sheet.cell_value(r, c) if c < sheet.ncols else "" for c in range(5)]
        if all(str(x).strip() == "" for x in cells):
            continue
        lines.append(RawLine(r + 1, *cells))
    return RawFile(path.name, file_hash(path), header, lines)
