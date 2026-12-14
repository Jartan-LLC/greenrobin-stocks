"""The opening rule on an order or leg named by id, through the public methods on both clients.

An opening order or leg on an option that isn't active, or whose record has no ``state``, is
refused right after its option's read: no account read, no POST, and no later leg's lookup. A
closing one is sent whatever the state. The listing and the POST are answered in every case, so
only the rule keeps them unsent. The states other than ``"active"`` are synthetic: every
captured option record is ``"active"``.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    InactiveOptionError,
    IncompleteResponseError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.option_orders.placement import support as single
from tests.option_orders.spreads import support as spreads

pytestmark = pytest.mark.unit

OTHER_OPTION_ID = "5a1e0000-0000-4000-8000-0000000000aa"


def without(record: dict[str, Any], field: str) -> dict[str, Any]:
    return {name: value for name, value in record.items() if name != field}


INACTIVE: dict[str, Callable[[], dict[str, Any]]] = {
    "inactive": lambda: {**single.option_record(), "state": "inactive"},
    "expired": lambda: {**single.option_record(), "state": "expired"},
}
STATELESS: dict[str, Callable[[], dict[str, Any]]] = {
    "removed": lambda: without(single.option_record(), "state"),
    "null": lambda: {**single.option_record(), "state": None},
    "empty": lambda: {**single.option_record(), "state": ""},
}


def answer_single_leg(http: HttpMock, record: dict[str, Any]) -> None:
    single.answer_id_lookup(http, record)
    single.answer_listing(http)
    single.answer_post(http)


def posted(http: HttpMock) -> int:
    return sum(call.request.method == "POST" for call in http.calls)


# A single-leg order by id


@pytest.mark.parametrize("state", INACTIVE)
@pytest.mark.parametrize("name", single.ID_METHODS)
def test_an_opening_order_on_an_inactive_option_is_refused_after_its_read(
    client: Any, http: HttpMock, name: str, state: str
):
    record = INACTIVE[state]()
    answer_single_leg(http, record)

    with pytest.raises(InactiveOptionError) as raised:
        single.place(client, name, position_effect="open")

    assert (raised.value.option_id, raised.value.state) == (single.OPTION_ID, record["state"])
    assert single.requests(http) == single.ID_LOOKUP


def test_the_refusal_names_the_id_sent_lower_cased(client: Any, http: HttpMock):
    answer_single_leg(http, INACTIVE["inactive"]())

    with pytest.raises(InactiveOptionError) as raised:
        single.place(
            client,
            "order_buy_option_limit_by_id",
            option_id=single.OPTION_ID.upper(),
            position_effect="open",
        )

    assert raised.value.option_id == single.OPTION_ID
    assert single.requests(http) == single.ID_LOOKUP


@pytest.mark.parametrize("record", STATELESS)
@pytest.mark.parametrize("name", single.ID_METHODS)
def test_an_opening_order_on_an_option_without_state_raises_incomplete_response(
    client: Any, http: HttpMock, name: str, record: str
):
    answer_single_leg(http, STATELESS[record]())

    with pytest.raises(IncompleteResponseError) as raised:
        single.place(client, name, position_effect="open")

    assert (raised.value.field, raised.value.subject) == ("state", single.OPTION_ID)
    assert single.requests(http) == single.ID_LOOKUP


@pytest.mark.parametrize(
    "record", [*INACTIVE.values(), STATELESS["removed"]], ids=[*INACTIVE, "removed"]
)
@pytest.mark.parametrize("name", single.ID_METHODS)
def test_a_closing_order_is_sent_whatever_the_options_state(
    client: Any, http: HttpMock, name: str, record: Callable[[], dict[str, Any]]
):
    answer_single_leg(http, record())

    single.place(client, name, position_effect="close")

    assert single.requests(http)[:-2] == single.ID_LOOKUP
    assert posted(http) == 1


def test_the_reads_own_checks_raise_before_the_opening_rule(client: Any, http: HttpMock):
    answer_single_leg(http, {**INACTIVE["inactive"](), "id": OTHER_OPTION_ID})

    with pytest.raises(UnexpectedResponseError):
        single.place(client, "order_buy_option_limit_by_id", position_effect="open")

    assert single.requests(http) == single.ID_LOOKUP


# A spread leg by id


def answer_spread(http: HttpMock, first: dict[str, Any], second: dict[str, Any]) -> None:
    """Answer every read of a spread whose legs are by id, and its POST."""
    spreads.answer_contract_lookups(http)
    spreads.answer_by_id(http, spreads.OPTION_ID, json=first)
    spreads.answer_by_id(http, spreads.SECOND_ID, json=second)
    spreads.answer_listing(http)
    spreads.answer_post(http)


def spread(client: Any, legs: list[dict[str, object]]) -> Any:
    return client.order_option_spread("aapl", 2, "debit", "0.35", spread=legs)


def test_an_inactive_opening_first_leg_stops_before_the_second_legs_read(
    client: Any, http: HttpMock
):
    answer_spread(http, {**spreads.option_record(), "state": "inactive"}, spreads.second_record())

    with pytest.raises(InactiveOptionError) as raised:
        spread(client, spreads.id_legs())

    assert raised.value.option_id == spreads.OPTION_ID
    assert spreads.requests(http) == [spreads.by_id_read(spreads.OPTION_ID)]


def test_an_inactive_opening_leg_after_a_contract_leg_is_refused_after_its_read(
    client: Any, http: HttpMock
):
    answer_spread(http, spreads.option_record(), {**spreads.second_record(), "state": "expired"})

    with pytest.raises(InactiveOptionError) as raised:
        spread(client, spreads.mixed_legs())

    assert (raised.value.option_id, raised.value.state) == (spreads.SECOND_ID, "expired")
    assert spreads.requests(http) == [
        spreads.INSTRUMENT_READ,
        spreads.search(spreads.STRIKE),
        spreads.by_id_read(spreads.SECOND_ID),
    ]


def test_an_opening_leg_without_state_raises_incomplete_response(client: Any, http: HttpMock):
    answer_spread(http, without(spreads.option_record(), "state"), spreads.second_record())

    with pytest.raises(IncompleteResponseError) as raised:
        spread(client, spreads.id_legs())

    assert (raised.value.field, raised.value.subject) == ("state", spreads.OPTION_ID)
    assert spreads.requests(http) == [spreads.by_id_read(spreads.OPTION_ID)]


def test_a_closing_leg_on_an_inactive_option_is_sent(client: Any, http: HttpMock):
    answer_spread(http, spreads.option_record(), {**spreads.second_record(), "state": "expired"})
    legs = [
        spreads.contract_leg(),
        spreads.id_leg(spreads.SECOND_ID, action="sell", effect="close"),
    ]

    spread(client, legs)

    assert spreads.requests(http)[:3] == [
        spreads.INSTRUMENT_READ,
        spreads.search(spreads.STRIKE),
        spreads.by_id_read(spreads.SECOND_ID),
    ]
    assert posted(http) == 1
