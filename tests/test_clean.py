"""Очистка: ошибки уходят в карантин с причиной и не теряются."""
from datetime import date
from decimal import Decimal

import pytest

from ilfa.clean.normalize import clean_file, norm_service, parse_date, parse_gender

TODAY = date(2026, 12, 1)


def raw_visit(**over):
    base = {"file_hash": "h1", "file_name": "Визит № 1.xls", "number": "1", "date_raw": "06.11.2025",
            "last_name": "Фамилия 1", "first_name": "Имя 1", "gender_raw": "Жен", "plan_mentioned": False}
    return base | over


def raw_line(row=13, **over):
    base = {"row_no": row, "name": "Гигиена", "doctor": "Врач Тестов А.", "qty": "1", "price": "5000", "amount": "4500"}
    return base | over


def test_valid_card():
    visit, bad = clean_file(raw_visit(), [raw_line()], TODAY)
    assert not bad and visit.visit_id == 1 and visit.visit_date == date(2025, 11, 6)
    line = visit.lines[0]
    assert line.amount == Decimal("4500.00") and line.discount == Decimal("500.00")


@pytest.mark.parametrize("text, reason", [("2025-11-06", "формате"), ("32.01.2025", "формате"), ("", "формате"),
                                          ("02.12.2026", "будущем")])
def test_bad_date_quarantines_whole_card(text, reason):
    visit, bad = clean_file(raw_visit(date_raw=text), [raw_line()], TODAY)
    assert visit is None
    assert len(bad) == 1 and bad[0].field == "date" and reason in bad[0].reason and bad[0].row_no is None


def test_bad_line_is_quarantined_but_card_survives():
    lines = [raw_line(13), raw_line(14, amount="abc"), raw_line(15, name="  "), raw_line(16, price="-5")]
    visit, bad = clean_file(raw_visit(), lines, TODAY)
    assert [ln.line_no for ln in visit.lines] == [13]
    assert {(b.row_no, b.field) for b in bad} == {(14, "amount"), (15, "service"), (16, "price")}
    assert all(b.reason for b in bad)


def test_empty_name_is_quarantined_without_pii():
    visit, bad = clean_file(raw_visit(last_name=" ", first_name="Имя 1"), [], TODAY)
    assert visit is None and bad[0].field == "name" and bad[0].value == ""


def test_card_without_services_is_kept():
    visit, bad = clean_file(raw_visit(), [], TODAY)
    assert visit is not None and not visit.has_services and not bad


def test_normalizers():
    assert norm_service("  Гигиена  «полная»  ") == 'Гигиена "полная"'
    assert parse_date("06.11.2025", TODAY) == date(2025, 11, 6)
    assert parse_gender("жен") == "Жен" and parse_gender("") is None and parse_gender("?") is None
