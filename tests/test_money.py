"""Деньги: только Decimal, ошибки не молчат."""
from decimal import Decimal

import pytest

from ilfa.domain.money import safe_sum, share, to_money


def test_to_money_parses_spaces_comma_and_float():
    assert to_money("22 000,5") == Decimal("22000.50")
    assert to_money(22000.0) == Decimal("22000.00")
    assert to_money(Decimal("1.005")) == Decimal("1.01")  # округление half-up


@pytest.mark.parametrize("bad", ["", "  ", "abc", float("nan"), float("inf"), True, None])
def test_to_money_rejects_garbage(bad):
    with pytest.raises(ValueError):
        to_money(bad)


def test_safe_sum_is_exact_and_decimal():
    total = safe_sum([0.1, 0.2, 0.3])
    assert total == Decimal("0.60") and isinstance(total, Decimal)
    assert 0.1 + 0.2 + 0.3 != 0.6  # на float сумма была бы неточной


def test_safe_sum_does_not_skip_bad_values():
    with pytest.raises(ValueError):
        safe_sum([100, "x"])


def test_share():
    assert share(Decimal("1"), Decimal("4")) == Decimal("0.2500")
    assert share(Decimal("1"), Decimal("0")) is None
