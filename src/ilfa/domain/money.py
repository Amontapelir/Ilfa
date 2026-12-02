"""Деньги: только Decimal, никакого float в расчётах."""
from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def to_money(value: object) -> Decimal:
    """Приводит значение ячейки к Decimal с копейками.

    Принимает Decimal, int, float, строку с пробелами и запятой.
    Пустое значение, NaN и бесконечность — ValueError.
    """
    if isinstance(value, bool):
        raise ValueError("логическое значение вместо суммы")
    if isinstance(value, Decimal):
        number = value
    else:
        text = str(value).replace(" ", "").replace(" ", "").replace(",", ".")
        if not text:
            raise ValueError("пустое значение")
        try:
            number = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"не число: {text!r}") from exc
    if not number.is_finite():
        raise ValueError("не конечное число")
    return number.quantize(CENT, rounding=ROUND_HALF_UP)


def safe_sum(values: Iterable[object]) -> Decimal:
    """Точная сумма. Любое нечисловое значение — ValueError, молча не пропускаем."""
    total = ZERO
    for value in values:
        total += to_money(value)
    return total


def share(part: Decimal, whole: Decimal) -> Decimal | None:
    """Доля part/whole или None, если делить не на что."""
    if whole == 0:
        return None
    return (part / whole).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
