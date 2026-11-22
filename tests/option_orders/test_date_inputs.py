"""An option order's ``expiration_date`` under the caller date rule, on both clients.

Each contract placement method and a spread's legs take a ``datetime.date`` or a
``YYYY-MM-DD`` string and send the day as ``YYYY-MM-DD``; a ``datetime`` raises
``TypeError`` and a string in another form ``ValueError``, before any request. Every reply
is registered before a refused call, so a request sent anyway would be answered and seen.
"""

import datetime
from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.option_orders.placement import support as placement
from tests.option_orders.spreads import support as spreads

pytestmark = pytest.mark.unit

SPREAD = "order_option_spread"
NAMES = [*placement.CONTRACT_METHODS, SPREAD]
DAY = datetime.date(2026, 1, 2)
# The day both suites' captured option expires on, as the lookup's search sends it.
SENT = "2026-01-02"


def answer(http: HttpMock, name: str) -> None:
    """Answer every request the call makes when it is accepted."""
    if name == SPREAD:
        spreads.answer_spread(http)
    else:
        placement.answer_placement(http, name)


def order(client: Client, name: str, day: object) -> Any:
    """Place ``name``'s valid order with ``day`` as the expiration date of every leg."""
    if name == SPREAD:
        legs = [
            spreads.contract_leg(expiration_date=day),
            spreads.contract_leg(spreads.SECOND_STRIKE, expiration_date=day, action="sell"),
        ]
        return client.order_option_spread("aapl", 2, "debit", "0.35", spread=legs)
    return placement.place(client, name, expiration_date=day)


def label(name: str) -> str:
    """How the method's refusal names the first expiration date."""
    return "spread[0].expiration_date" if name == SPREAD else "expiration_date"


@pytest.mark.parametrize("name", NAMES)
def test_a_date_is_accepted_and_sent_as_its_day(client: Client, http: HttpMock, name: str):
    answer(http, name)

    order(client, name, DAY)

    sent = placement.requests(http)
    searched = [query for _, url, query, _ in sent if url == placement.OPTION_INSTRUMENTS]
    assert [query["expiration_dates"] for query in searched] == [SENT] * (
        2 if name == SPREAD else 1
    )
    assert sent[-1][0] == "POST"


@pytest.mark.parametrize("name", NAMES)
def test_a_datetime_is_refused_with_a_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    answer(http, name)

    with pytest.raises(TypeError) as raised:
        order(client, name, datetime.datetime(2026, 1, 2, 9, 30, tzinfo=datetime.UTC))

    assert str(raised.value).startswith(
        f"{label(name)} must be a datetime.date or a str written YYYY-MM-DD, not datetime; "
    )
    assert http.calls == []


@pytest.mark.parametrize("value", ["2026-1-2", "2026-02-30", "2026-01-02T00:00:00Z"])
@pytest.mark.parametrize("name", NAMES)
def test_a_malformed_day_is_refused_with_a_value_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str, value: str
):
    answer(http, name)

    with pytest.raises(
        ValueError,
        match=placement.exactly(
            f"{label(name)} must be a calendar day written YYYY-MM-DD, not {value!r}"
        ),
    ):
        order(client, name, value)

    assert http.calls == []


@pytest.mark.parametrize("days", [(SENT, DAY), (DAY, SENT)], ids=["str-then-date", "date-then-str"])
def test_legs_naming_one_day_in_two_forms_name_the_same_option(
    client: Client, http: HttpMock, days: tuple[object, object]
):
    spreads.answer_spread(http)
    legs = [
        spreads.contract_leg(expiration_date=days[0]),
        spreads.contract_leg(expiration_date=days[1], action="sell"),
    ]

    with pytest.raises(
        ValueError,
        match=placement.exactly(
            "spread[0] and spread[1] name the same option; a spread names each option once"
        ),
    ):
        client.order_option_spread("aapl", 2, "debit", "0.35", spread=legs)

    assert http.calls == []
