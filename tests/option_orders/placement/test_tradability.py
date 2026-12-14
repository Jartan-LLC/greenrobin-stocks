"""The opening rule's tradability half, through the public methods on both clients.

An opening order or leg on an option whose ``tradability`` isn't exactly ``"tradable"`` is
refused right after its option's lookup, whether the order names the option by contract or by
id: no account read, no POST, and no later leg's lookup. A record with no ``tradability`` raises
``IncompleteResponseError``. A closing one is sent whatever the word. The listing and the POST are
answered in every case, so only the rule keeps them unsent. ``"made_up_word"`` is synthetic: every
recorded option holds ``"tradable"``, and no other word is matched as if seen.

A close by contract on an option that isn't active finds nothing, since the contract search keeps
active options only: ``OptionNotFoundError``, with no account read and no POST.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    InactiveOptionError,
    IncompleteResponseError,
    OptionNotFoundError,
)
from tests.conftest import HttpMock
from tests.option_orders.placement import support as single
from tests.option_orders.spreads import support as spreads

pytestmark = pytest.mark.unit

WORD = "made_up_word"


def refusal(option_id: str) -> str:
    """The exact message of the refusal for the option ``option_id`` holding ``WORD``."""
    return single.exactly(
        f"option {option_id!r} has tradability {WORD!r}, not 'tradable'; "
        "an opening order on it is refused"
    )


def without(record: dict[str, Any], field: str) -> dict[str, Any]:
    return {name: value for name, value in record.items() if name != field}


Change = Callable[[dict[str, Any]], dict[str, Any]]


def untradable(record: dict[str, Any]) -> dict[str, Any]:
    return {**record, "tradability": WORD}


def inactive(record: dict[str, Any]) -> dict[str, Any]:
    return {**record, "state": "inactive"}


NO_TRADABILITY: dict[str, Change] = {
    "removed": lambda record: without(record, "tradability"),
    "null": lambda record: {**record, "tradability": None},
    "empty": lambda record: {**record, "tradability": ""},
}


def posted(http: HttpMock) -> int:
    return sum(call.request.method == "POST" for call in http.calls)


# A single-leg order


def answer_single_leg(http: HttpMock, name: str, change: Change) -> None:
    """Answer the method's lookup with its option record changed, the listing and the POST."""
    if single.is_by_id(name):
        single.answer_id_lookup(http, change(single.option_record()))
    else:
        page = single.option_page()
        page["results"][0] = change(page["results"][0])
        single.answer_contract_lookup(http, page)
    single.answer_listing(http)
    single.answer_post(http)


@pytest.mark.parametrize("name", single.METHODS)
def test_an_opening_order_on_an_untradable_option_is_refused_after_its_lookup(
    client: Any, http: HttpMock, name: str
):
    answer_single_leg(http, name, untradable)

    with pytest.raises(ValueError, match=refusal(single.OPTION_ID)):
        single.place(client, name, position_effect="open")

    assert single.requests(http) == single.lookup_requests(name)


def test_the_refusal_names_the_id_sent_lower_cased(client: Any, http: HttpMock):
    answer_single_leg(http, "order_buy_option_limit_by_id", untradable)

    with pytest.raises(ValueError, match=refusal(single.OPTION_ID)):
        single.place(
            client,
            "order_buy_option_limit_by_id",
            option_id=single.OPTION_ID.upper(),
            position_effect="open",
        )

    assert single.requests(http) == single.ID_LOOKUP


@pytest.mark.parametrize("record", NO_TRADABILITY)
@pytest.mark.parametrize("name", single.METHODS)
def test_an_opening_order_on_an_option_without_tradability_raises_incomplete_response(
    client: Any, http: HttpMock, name: str, record: str
):
    answer_single_leg(http, name, NO_TRADABILITY[record])

    with pytest.raises(IncompleteResponseError) as raised:
        single.place(client, name, position_effect="open")

    assert (raised.value.field, raised.value.subject) == ("tradability", single.OPTION_ID)
    assert single.requests(http) == single.lookup_requests(name)


def test_the_state_is_checked_before_the_tradability(client: Any, http: HttpMock):
    answer_single_leg(
        http, "order_buy_option_limit_by_id", lambda record: inactive(untradable(record))
    )

    with pytest.raises(InactiveOptionError):
        single.place(client, "order_buy_option_limit_by_id", position_effect="open")

    assert single.requests(http) == single.ID_LOOKUP


@pytest.mark.parametrize(
    "change", [untradable, NO_TRADABILITY["removed"]], ids=["made_up_word", "removed"]
)
@pytest.mark.parametrize("name", single.METHODS)
def test_a_closing_order_is_sent_whatever_the_options_tradability(
    client: Any, http: HttpMock, name: str, change: Change
):
    answer_single_leg(http, name, change)

    single.place(client, name, position_effect="close")

    assert single.requests(http)[:-2] == single.lookup_requests(name)
    assert single.requests(http)[-2] == single.LISTING
    assert posted(http) == 1


@pytest.mark.parametrize("effect", ["open", "close"])
@pytest.mark.parametrize("name", single.CONTRACT_METHODS)
def test_an_order_by_contract_on_an_inactive_option_finds_no_option(
    client: Any, http: HttpMock, name: str, effect: str
):
    answer_single_leg(http, name, inactive)

    with pytest.raises(OptionNotFoundError):
        single.place(client, name, position_effect=effect)

    assert single.requests(http) == single.CONTRACT_LOOKUP


# A spread leg


def answer_spread(
    http: HttpMock, *, first: Change | None = None, second: Change | None = None
) -> None:
    """Answer every read of a spread whose legs are by contract or by id, and its POST.

    ``first`` changes the captured option's record and search result, ``second`` the second
    option's, wherever the spread reads them.
    """

    def changed(record: dict[str, Any], change: Change | None) -> dict[str, Any]:
        return record if change is None else change(record)

    spreads.answer_instrument(http)
    for strike, page, change in (
        (spreads.STRIKE, spreads.option_page(), first),
        (spreads.SECOND_STRIKE, spreads.second_page(), second),
    ):
        page["results"][0] = changed(page["results"][0], change)
        spreads.answer_search(http, strike, json=page)
    spreads.answer_by_id(http, spreads.OPTION_ID, json=changed(spreads.option_record(), first))
    spreads.answer_by_id(http, spreads.SECOND_ID, json=changed(spreads.second_record(), second))
    spreads.answer_listing(http)
    spreads.answer_post(http)


def spread(client: Any, name: str, legs: list[dict[str, object]]) -> Any:
    _, leading, _ = next(call for call in spreads.METHODS if call[0] == name)
    return getattr(client, name)(*leading, spread=legs)


@pytest.mark.parametrize("name", spreads.METHOD_NAMES)
def test_an_untradable_opening_first_leg_by_id_stops_before_the_second_legs_lookup(
    client: Any, http: HttpMock, name: str
):
    answer_spread(http, first=untradable)

    with pytest.raises(ValueError, match=refusal(spreads.OPTION_ID)):
        spread(client, name, spreads.id_legs())

    assert spreads.requests(http) == [spreads.by_id_read(spreads.OPTION_ID)]


@pytest.mark.parametrize("name", spreads.METHOD_NAMES)
def test_an_untradable_opening_first_leg_by_contract_stops_before_the_second_legs_lookup(
    client: Any, http: HttpMock, name: str
):
    answer_spread(http, first=untradable)

    with pytest.raises(ValueError, match=refusal(spreads.OPTION_ID)):
        spread(client, name, spreads.contract_legs())

    assert spreads.requests(http) == [spreads.INSTRUMENT_READ, spreads.search(spreads.STRIKE)]


def test_an_untradable_opening_leg_by_id_after_a_contract_leg_is_refused_after_its_read(
    client: Any, http: HttpMock
):
    answer_spread(http, second=untradable)

    with pytest.raises(ValueError, match=refusal(spreads.SECOND_ID)):
        spread(client, "order_option_spread", spreads.mixed_legs())

    assert spreads.requests(http) == [
        spreads.INSTRUMENT_READ,
        spreads.search(spreads.STRIKE),
        spreads.by_id_read(spreads.SECOND_ID),
    ]


@pytest.mark.parametrize("record", NO_TRADABILITY)
@pytest.mark.parametrize(
    ("legs", "lookup"),
    [
        (spreads.id_legs, [spreads.by_id_read(spreads.OPTION_ID)]),
        (spreads.contract_legs, [spreads.INSTRUMENT_READ, spreads.search(spreads.STRIKE)]),
    ],
    ids=["by_id", "by_contract"],
)
def test_an_opening_leg_without_tradability_raises_incomplete_response(
    client: Any,
    http: HttpMock,
    legs: Callable[[], list[dict[str, object]]],
    lookup: list[spreads.Sent],
    record: str,
):
    answer_spread(http, first=NO_TRADABILITY[record])

    with pytest.raises(IncompleteResponseError) as raised:
        spread(client, "order_option_spread", legs())

    assert (raised.value.field, raised.value.subject) == ("tradability", spreads.OPTION_ID)
    assert spreads.requests(http) == lookup


@pytest.mark.parametrize(
    "second_leg",
    [
        spreads.id_leg(spreads.SECOND_ID, action="sell", effect="close"),
        spreads.contract_leg(spreads.SECOND_STRIKE, action="sell", effect="close"),
    ],
    ids=["by_id", "by_contract"],
)
def test_a_closing_leg_on_an_untradable_option_is_sent(
    client: Any, http: HttpMock, second_leg: dict[str, object]
):
    answer_spread(http, second=untradable)

    spread(client, "order_option_spread", [spreads.contract_leg(), second_leg])

    assert spreads.requests(http)[-2] == spreads.LISTING
    assert posted(http) == 1


def test_a_closing_leg_by_contract_on_an_inactive_option_finds_no_option(
    client: Any, http: HttpMock
):
    answer_spread(http, second=inactive)
    legs = [
        spreads.contract_leg(),
        spreads.contract_leg(spreads.SECOND_STRIKE, action="sell", effect="close"),
    ]

    with pytest.raises(OptionNotFoundError):
        spread(client, "order_option_spread", legs)

    assert spreads.requests(http) == spreads.CONTRACT_LOOKUPS
