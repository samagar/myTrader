from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest

from mytrader.api.serialize import to_json


@dataclass
class Inner:
    money: D | None


def test_decimal_is_a_plain_string():
    assert to_json(D("1.50")) == "1.50"
    assert to_json(D("1E+3")) == "1000"
    assert to_json(D("-0.000001")) == "-0.000001"


def test_none_stays_none():
    assert to_json({"a": None, "b": Inner(None)}) == {"a": None, "b": {"money": None}}


def test_dates_are_iso():
    assert to_json(date(2026, 11, 5)) == "2026-11-05"
    moment = datetime(2026, 11, 5, 15, tzinfo=timezone.utc)
    assert to_json(moment) == "2026-11-05T15:00:00+00:00"


def test_nesting_and_scalars_pass_through():
    assert to_json([Inner(D("2")), {"n": 3, "s": "x", "b": True}]) == [
        {"money": "2"}, {"n": 3, "s": "x", "b": True}
    ]


def test_a_float_is_refused():
    with pytest.raises(TypeError):
        to_json({"money": 1.5})


@dataclass
class Holding:
    accounts: list[str]


@pytest.mark.parametrize("account, shown", [
    ("5QR123451234", "\u2022\u2022\u2022\u20221234"),
    ("1234", "\u2022\u2022\u2022\u20221234"),
    ("12", "\u2022\u2022\u2022\u202212"),
])
def test_accounts_show_the_last_four_characters(account, shown):
    assert to_json(Holding([account])) == {"accounts": [shown]}


def test_masking_leaves_the_object_alone():
    holding = Holding(["5QR123451234"])
    to_json([holding])
    assert holding.accounts == ["5QR123451234"]
