"""Сегменты по правилам из rules.yaml, с объяснением «почему пациент в сегменте».

Модуль чистый: на входе словарь признаков пациента, на выходе список попаданий.
"""
from __future__ import annotations

import operator
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

_COMPARE = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt,
            "==": operator.eq, "!=": operator.ne}


@dataclass(frozen=True)
class Hit:
    """Пациент попал в сегмент; reason — человекочитаемое объяснение."""

    code: str
    title: str
    reason: str


def condition_met(cond: Mapping, features: Mapping) -> bool:
    """Проверяет одно условие. Пустой признак условие не выполняет (кроме null/notnull)."""
    value, op = features.get(cond["field"]), cond["op"]
    if op == "null":
        return value is None
    if op == "notnull":
        return value is not None
    if value is None:
        return False
    if op == "true":
        return bool(value) is True
    if op == "false":
        return bool(value) is False
    return bool(_COMPARE[op](value, cond["value"]))


def describe(cond: Mapping, features: Mapping, labels: Mapping[str, str]) -> str:
    """Короткая фраза о том, чем выполнено условие."""
    name = labels.get(cond["field"], cond["field"])
    value = features.get(cond["field"])
    if cond["op"] in ("true", "false", "null", "notnull"):
        return name if cond["op"] == "true" else f"{name}: {'нет' if cond['op'] == 'false' else 'не задано'}"
    shown = round(float(value), 2) if isinstance(value, Decimal | float) else value
    return f"{name} = {shown} (порог {cond['op']} {cond['value']})"


def all_met(conds: list[Mapping], features: Mapping) -> bool:
    return all(condition_met(c, features) for c in conds)


def explain(conds: list[Mapping], features: Mapping, labels: Mapping[str, str]) -> str:
    return "; ".join(describe(c, features, labels) for c in conds)


def evaluate_segments(features: Mapping, segments: Mapping[str, Mapping], labels: Mapping[str, str]) -> list[Hit]:
    """Сегменты пациента по его признакам. Порядок — как в rules.yaml."""
    return [Hit(code, spec["title"], explain(spec["when"], features, labels))
            for code, spec in segments.items() if all_met(spec["when"], features)]
