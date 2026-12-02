"""Ключ пациента «фамилия|имя» и отчёт о конфликтах пола.

По условию кейса ФИО однозначно определяет пациента. В выгрузке нет отчества,
поэтому ключ строится по фамилии и имени. Нечёткого объединения нет:
похожие имена не склеиваются.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable

from ilfa.domain.models import Visit

_SPACES = re.compile(r"\s+")


def _norm(part: str) -> str:
    return _SPACES.sub(" ", part.replace(" ", " ")).strip().lower().replace("ё", "е")


def patient_key(last_name: str, first_name: str) -> str:
    """Нормализованный ключ. Пустая фамилия или имя — ValueError."""
    last, first = _norm(last_name), _norm(first_name)
    if not last or not first:
        raise ValueError("пустая фамилия или имя")
    return f"{last}|{first}"


def gender_conflicts(visits: Iterable[Visit]) -> dict[str, set[str]]:
    """Пациенты, у которых в разных карточках указан разный пол.

    Это признак тёзок, которых ключ склеил в одного человека. Отчёт для ручной проверки.
    """
    seen: dict[str, set[str]] = defaultdict(set)
    for v in visits:
        if v.gender:
            seen[v.patient_key].add(v.gender)
    return {k: g for k, g in seen.items() if len(g) > 1}
