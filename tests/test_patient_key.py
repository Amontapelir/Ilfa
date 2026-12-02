"""Ключ пациента и отчёт о конфликтах пола."""
from datetime import date

import pytest

from ilfa.clean.patient_key import gender_conflicts, patient_key
from ilfa.domain.models import Visit


def visit(key: str, gender: str | None, visit_id: int = 1) -> Visit:
    return Visit(visit_id=visit_id, patient_key=key, last_name="Ф", first_name="И", gender=gender,
                 visit_date=date(2026, 1, 1), source_file="f", file_hash="h")


def test_key_ignores_case_spaces_and_yo():
    assert patient_key("  Фёдоров ", "АЛЁНА") == patient_key("федоров", "алена") == "федоров|алена"
    assert patient_key("Фамилия  1", "Имя 1") == "фамилия 1|имя 1"


def test_key_does_not_merge_similar_names():
    assert patient_key("Иванов", "Иван") != patient_key("Иванова", "Иван")


@pytest.mark.parametrize("last, first", [("", "Имя"), ("Фамилия", "  ")])
def test_empty_part_is_error(last, first):
    with pytest.raises(ValueError):
        patient_key(last, first)


def test_gender_conflicts_report():
    visits = [visit("a|b", "Жен", 1), visit("a|b", "Муж", 2), visit("c|d", "Жен", 3), visit("c|d", None, 4)]
    assert gender_conflicts(visits) == {"a|b": {"Жен", "Муж"}}
