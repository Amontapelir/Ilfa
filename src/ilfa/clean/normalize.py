"""Нормализация полей карточки визита.

`clean_file` превращает сырые значения в модель Visit. Всё, что не удалось
разобрать, не теряется: возвращается записью карантина с причиной.
Значения ФИО в карантин не пишутся.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ilfa import config
from ilfa.clean.patient_key import patient_key
from ilfa.domain.models import ServiceLine, Visit
from ilfa.domain.money import to_money

_SPACES = re.compile(r"\s+")
_QUOTES = str.maketrans({"«": '"', "»": '"', "“": '"', "”": '"', "„": '"', "‚": ","})
_GENDERS = {"жен": "Жен", "ж": "Жен", "муж": "Муж", "м": "Муж"}


@dataclass(frozen=True)
class Quarantine:
    """Что не прошло очистку. row_no=None — проблема всей карточки."""

    file_hash: str
    file_name: str
    row_no: int | None
    field: str
    value: str
    reason: str


def parse_date(text: str, today: date | None = None) -> date:
    """Дата `ДД.ММ.ГГГГ`. Нечитаемая или будущая — ValueError с причиной."""
    try:
        parsed = datetime.strptime(text.strip(), config.DATE_FORMAT).date()
    except ValueError as exc:
        raise ValueError("дата не в формате ДД.ММ.ГГГГ") from exc
    if parsed > (today or date.today()):
        raise ValueError("дата в будущем")
    return parsed


def parse_gender(text: str) -> str | None:
    """Пол: «Жен» или «Муж». Пустое и незнакомое — None, по имени пол не угадываем."""
    return _GENDERS.get(text.strip().lower())


def norm_service(text: str) -> str:
    """Название услуги: пробелы, кавычки; регистр сохраняется."""
    return _SPACES.sub(" ", text.replace(" ", " ").translate(_QUOTES)).strip()


def norm_doctor(text: str) -> str:
    """ФИО врача: свернуть пробелы."""
    return _SPACES.sub(" ", text.replace(" ", " ")).strip()


def _money_or_none(value: str, row_no: int, field: str, ctx: tuple[str, str], bad: list[Quarantine]) -> Decimal | None:
    try:
        number = to_money(value)
    except ValueError as exc:
        bad.append(Quarantine(*ctx, row_no, field, value, f"не сумма: {exc}"))
        return None
    if number < 0:
        bad.append(Quarantine(*ctx, row_no, field, value, "отрицательное значение"))
        return None
    return number


def clean_file(raw_visit: dict, raw_lines: list[dict], today: date | None = None) -> tuple[Visit | None, list[Quarantine]]:
    """Очищает одну карточку.

    Вход: строка raw_visits и строки raw_lines (словари со строковыми значениями).
    Выход: Visit или None, если карточку принять нельзя, и список записей карантина.
    Плохая строка услуги отбрасывается отдельно, остальная карточка сохраняется.
    """
    ctx = (raw_visit["file_hash"], raw_visit["file_name"])
    bad: list[Quarantine] = []

    try:
        visit_id = int(Decimal(raw_visit["number"]))
    except Exception:
        bad.append(Quarantine(*ctx, None, "number", raw_visit["number"], "номер визита не число"))
        return None, bad
    try:
        visit_date = parse_date(raw_visit["date_raw"], today)
    except ValueError as exc:
        bad.append(Quarantine(*ctx, None, "date", raw_visit["date_raw"], str(exc)))
        return None, bad
    try:
        key = patient_key(raw_visit["last_name"], raw_visit["first_name"])
    except ValueError as exc:
        bad.append(Quarantine(*ctx, None, "name", "", str(exc)))
        return None, bad

    lines: list[ServiceLine] = []
    for raw in raw_lines:
        row = raw["row_no"]
        name = norm_service(raw["name"])
        if not name:
            bad.append(Quarantine(*ctx, row, "service", "", "пустое название услуги"))
            continue
        before = len(bad)
        qty = _money_or_none(raw["qty"], row, "qty", ctx, bad)
        price = _money_or_none(raw["price"], row, "price", ctx, bad)
        amount = _money_or_none(raw["amount"], row, "amount", ctx, bad)
        if len(bad) > before:
            continue
        lines.append(ServiceLine(line_no=row, service_name=name, doctor=norm_doctor(raw["doctor"]),
                                 qty=qty, price=price, amount=amount))

    visit = Visit(
        visit_id=visit_id, patient_key=key, last_name=raw_visit["last_name"].strip(),
        first_name=raw_visit["first_name"].strip(), gender=parse_gender(raw_visit["gender_raw"]),
        visit_date=visit_date, plan_mentioned=bool(raw_visit["plan_mentioned"]),
        source_file=raw_visit["file_name"], file_hash=raw_visit["file_hash"], lines=lines,
    )
    return visit, bad
