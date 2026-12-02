"""Минимальная запись .xls (BIFF8 в контейнере OLE2) на stdlib.

Нужна только для синтетических примеров: xlwt в зависимостях нет. Файл читается
xlrd; Excel может предложить восстановить книгу, потому что стилей в ней нет.
"""
from __future__ import annotations

import struct

END_OF_CHAIN, FREE, FAT_SECTOR = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD
SECTOR = 512


def _rec(rec_type: int, data: bytes) -> bytes:
    return struct.pack("<HH", rec_type, len(data)) + data


def _bof(kind: int) -> bytes:
    return _rec(0x0809, struct.pack("<HHHHII", 0x0600, kind, 0x0DBB, 0x07CC, 0, 6))


def _label(row: int, col: int, text: str) -> bytes:
    return _rec(0x0204, struct.pack("<HHHHB", row, col, 0, len(text), 1) + text.encode("utf-16le"))


def _number(row: int, col: int, value: float) -> bytes:
    return _rec(0x0203, struct.pack("<HHHd", row, col, 0, value))


def workbook_stream(rows: list[list[object]], sheet_name: str = "Лист1") -> bytes:
    """Поток Workbook: один лист, строки списков; str → текст, int/float → число, None → пусто."""
    sheet = _bof(0x0010)
    ncols = max((len(r) for r in rows), default=1)
    sheet += _rec(0x0200, struct.pack("<IIHHH", 0, len(rows), 0, ncols, 0))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if isinstance(value, bool) or value is None:
                continue
            sheet += _number(r, c, float(value)) if isinstance(value, int | float) else _label(r, c, str(value))
    sheet += _rec(0x000A, b"")

    name = sheet_name.encode("utf-16le")

    def glob(offset: int) -> bytes:
        return (_bof(0x0005) + _rec(0x0042, struct.pack("<H", 1200))
                + _rec(0x0085, struct.pack("<IBBBB", offset, 0, 0, len(sheet_name), 1) + name)
                + _rec(0x000A, b""))

    offset = len(glob(0))
    return glob(offset) + sheet


def write_xls(path, rows: list[list[object]]) -> None:
    """Пишет .xls: заголовок OLE2, таблица размещения, каталог, поток Workbook (не короче 4096 байт)."""
    stream = workbook_stream(rows)
    stream += b"\x00" * (max(4096, -(-len(stream) // SECTOR) * SECTOR) - len(stream))
    n_data = len(stream) // SECTOR
    fat = [FAT_SECTOR, END_OF_CHAIN] + list(range(3, 3 + n_data - 1)) + [END_OF_CHAIN]
    fat += [FREE] * (SECTOR // 4 - len(fat))

    header = bytearray(SECTOR)
    header[0:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    struct.pack_into("<HHHHH", header, 24, 0x003E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<IIIIIIIII", header, 40, 0, 1, 1, 0, 4096, END_OF_CHAIN, 0, END_OF_CHAIN, 0)
    struct.pack_into("<109I", header, 76, 0, *([FREE] * 108))

    def entry(name: str, kind: int, child: int, start: int, size: int) -> bytes:
        raw = name.encode("utf-16le")
        e = bytearray(128)
        e[0:len(raw)] = raw
        struct.pack_into("<HBB", e, 64, len(raw) + 2 if name else 0, kind, 1)
        struct.pack_into("<III", e, 68, FREE, FREE, child)
        struct.pack_into("<II", e, 116, start, size)
        return bytes(e)

    empty = entry("", 0, FREE, 0, 0)
    directory = entry("Root Entry", 5, 1, END_OF_CHAIN, 0) + entry("Workbook", 2, FREE, 2, len(stream)) + empty * 2
    with open(path, "wb") as f:
        f.write(bytes(header) + struct.pack("<128I", *fat) + directory + stream)
