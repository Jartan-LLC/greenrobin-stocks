"""The live suite's report terms: every line holds method names, class names, counts and field names.

The models here are this test's own, built from payloads that carry planted values in
declared fields, in undeclared fields and in mapping keys, so a line that quoted any value
would hold one of them.
"""

from decimal import Decimal

import pytest

from greenrobin_stocks import RequestRefusedError
from greenrobin_stocks._models.base import Model, build, model_field, number_field, text_field
from tests.integration.report import (
    NO_STATUS,
    NOTHING_TO_READ,
    failure_line,
    result_line,
    skip_line,
)

pytestmark = pytest.mark.unit

PLANTED_SYMBOL = "sym-Qa7Rt"
PLANTED_PRICE = "4817.2093"
PLANTED_NAME = "name-Vu3Kp"
PLANTED_UNDECLARED = "und-Mz8Lw"
PLANTED_KEY = "key-Hs5Nd"
PLANTED_OTHER_KEY = "key-Bj2Xc"
PLANTED_MESSAGE = "msg-Ty6Gf"
PLANTED_BODY = "body-Pe4Wo"
PLANTED = (
    PLANTED_SYMBOL,
    PLANTED_PRICE,
    PLANTED_NAME,
    PLANTED_UNDECLARED,
    PLANTED_KEY,
    PLANTED_OTHER_KEY,
    PLANTED_MESSAGE,
    PLANTED_BODY,
)


class Leaf(Model):
    symbol: str | None = text_field()
    price: Decimal | None = number_field()


class Holder(Model):
    name: str | None = text_field()
    leaf: Leaf | None = model_field(Leaf)
    note: str | None = text_field()


def leaf(**payload: object) -> Leaf:
    return build(Leaf, {**payload, "undeclared": PLANTED_UNDECLARED})


FULL = leaf(symbol=PLANTED_SYMBOL, price=PLANTED_PRICE)
PRICE_ONLY = leaf(price=PLANTED_PRICE)
SYMBOL_ONLY = leaf(symbol=PLANTED_SYMBOL, price="")
EMPTY = leaf(symbol=None)


class StatusError(Exception):
    def __init__(self, status: object) -> None:
        super().__init__(PLANTED_MESSAGE)
        self.status = status
        self.body = PLANTED_BODY


def assert_no_planted(line: str) -> None:
    assert [value for value in PLANTED if value in line] == []


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (FULL, "get_x: fields symbol, price"),
        (PRICE_ONLY, "get_x: fields price"),
        (SYMBOL_ONLY, "get_x: fields symbol"),
        (EMPTY, "get_x: fields none"),
        (
            build(Holder, {"name": PLANTED_NAME, "leaf": {"symbol": PLANTED_SYMBOL}}),
            "get_x: fields name, leaf",
        ),
        ([PRICE_ONLY, SYMBOL_ONLY, FULL], "get_x: 3 items; fields price, symbol"),
        ((SYMBOL_ONLY, PRICE_ONLY), "get_x: 2 items; fields symbol, price"),
        ([], "get_x: 0 items"),
        ([EMPTY, EMPTY], "get_x: 2 items"),
        ([PLANTED_SYMBOL, PLANTED_PRICE], "get_x: 2 items"),
        (
            {PLANTED_KEY: PRICE_ONLY, PLANTED_OTHER_KEY: [SYMBOL_ONLY, PLANTED_NAME]},
            "get_x: 2 entries; fields price, symbol",
        ),
        ({PLANTED_KEY: PLANTED_NAME}, "get_x: 1 entries"),
        ({}, "get_x: 0 entries"),
        (4817, "get_x: int"),
        (True, "get_x: bool"),
        (None, "get_x: NoneType"),
        (Decimal(PLANTED_PRICE), "get_x: Decimal"),
        (PLANTED_NAME, f"get_x: str of {len(PLANTED_NAME)}"),
        (frozenset({PLANTED_KEY, PLANTED_OTHER_KEY}), "get_x: frozenset of 2"),
    ],
)
def test_result_line_reports_shape_only(value: object, expected: str) -> None:
    line = result_line("get_x", value)

    assert line == expected
    assert_no_planted(line)


@pytest.mark.parametrize(
    ("status", "shown"),
    [(503, "503"), (None, NO_STATUS), (True, NO_STATUS), ("503", NO_STATUS)],
)
def test_failure_line_shows_an_int_status_only(status: object, shown: str) -> None:
    line = failure_line("get_x", StatusError(status))

    assert line == f"get_x: StatusError {shown}"
    assert_no_planted(line)


def test_failure_line_without_a_status_attribute() -> None:
    line = failure_line("get_x", ValueError(PLANTED_MESSAGE))

    assert line == "get_x: ValueError no status"


def test_failure_line_of_a_refusal_holds_no_message_or_body() -> None:
    error = RequestRefusedError(
        method="GET",
        url=f"https://api.robinhood.com/{PLANTED_KEY}/",
        status=400,
        body={"detail": PLANTED_BODY},
        detail=PLANTED_MESSAGE,
    )

    line = failure_line("get_x", error)

    assert line == "get_x: RequestRefusedError 400"
    assert_no_planted(line)


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        (NOTHING_TO_READ, "get_x: skipped: nothing to read"),
        ("KeyError", "get_x: skipped: KeyError"),
    ],
)
def test_skip_line(reason: str, expected: str) -> None:
    assert skip_line("get_x", reason) == expected


def test_report_term_constants() -> None:
    assert (NO_STATUS, NOTHING_TO_READ) == ("no status", "nothing to read")
