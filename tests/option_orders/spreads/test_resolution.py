"""The leg resolver and the found-option checks.

The resolver runs through the harness client's ``_run`` on both drivers over the real
lookups; nothing is stubbed.
"""

import dataclasses
import logging
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    InactiveOptionError,
    IncompleteResponseError,
    OptionInstrument,
    OptionNotFoundError,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._option_orders._spreads.legs import SpreadLeg, spread_order
from greenrobin_stocks._option_orders._spreads.resolution import (
    check_distinct_options,
    found_option_urls,
    resolve_spread_legs,
)
from greenrobin_stocks._request.recordfilter import SENDING
from tests.conftest import HttpMock
from tests.option_orders.spreads.support import (
    CONTRACT_LOOKUPS,
    INSTRUMENT_READ,
    INSTRUMENTS,
    OPTION_ID,
    OPTION_URL,
    SECOND_ID,
    SECOND_STRIKE,
    SECOND_URL,
    STRIKE,
    answer_by_id,
    answer_contract_lookups,
    answer_instrument,
    answer_search,
    by_id_read,
    contract_leg,
    contract_legs,
    id_leg,
    id_legs,
    mixed_legs,
    option_record,
    requests,
    search,
    second_record,
)

pytestmark = pytest.mark.unit


def legs_of(spread: list[dict[str, object]]) -> tuple[SpreadLeg, ...]:
    """The checked legs of ``spread``, as stage 1 makes them."""
    return spread_order(
        symbol="aapl",
        quantity=2,
        direction="debit",
        price="0.35",
        spread=spread,
        account_number=None,
        time_in_force="gtc",
    ).legs


def resolve(client: Client, spread: list[dict[str, object]]) -> list[OptionInstrument]:
    return client._run(resolve_spread_legs(client._state, legs_of(spread)))


# Each leg's requests, in leg order


def test_contract_legs_resolve_in_leg_order(client: Client, http: HttpMock):
    answer_contract_lookups(http)

    found = resolve(client, contract_legs())

    assert [(o.id, o.url) for o in found] == [(OPTION_ID, OPTION_URL), (SECOND_ID, SECOND_URL)]
    assert requests(http) == CONTRACT_LOOKUPS


def test_id_legs_resolve_in_leg_order_with_only_the_by_id_reads(client: Client, http: HttpMock):
    answer_by_id(http, OPTION_ID)
    answer_by_id(http, SECOND_ID)

    found = resolve(client, id_legs())

    assert [o.id for o in found] == [OPTION_ID, SECOND_ID]
    assert requests(http) == [by_id_read(OPTION_ID), by_id_read(SECOND_ID)]


def test_mixed_legs_resolve_in_leg_order(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID)

    found = resolve(client, mixed_legs())

    assert [o.id for o in found] == [OPTION_ID, SECOND_ID]
    assert requests(http) == [INSTRUMENT_READ, search(STRIKE), by_id_read(SECOND_ID)]


# A refused leg sends nothing for any leg


REFUSED_CONTRACT = contract_leg(SECOND_STRIKE, expiration_date="2026-1-2", action="sell")
REFUSED_ID = id_leg("not-an-option-id", action="sell")


@pytest.mark.parametrize(
    ("spread", "error"),
    [
        ([contract_leg(), REFUSED_CONTRACT], ValueError),
        ([id_leg(), REFUSED_ID], ValueError),
        ([contract_leg(), id_leg(7, action="sell")], TypeError),
    ],
    ids=["contract-date", "id-form", "id-type"],
)
def test_a_refused_last_leg_sends_nothing(
    client: Client, http: HttpMock, spread: list[dict[str, object]], error: type[Exception]
):
    with pytest.raises(error) as raised:
        resolve(client, spread)

    assert type(raised.value) is error
    assert http.calls == []


@pytest.mark.parametrize("bad", [REFUSED_CONTRACT, REFUSED_ID], ids=["contract-date", "id-form"])
def test_a_refused_first_leg_sends_nothing(client: Client, http: HttpMock, bad: dict[str, object]):
    with pytest.raises(ValueError, match=r"expiration_date|option_id"):
        resolve(client, [bad, contract_leg(SECOND_STRIKE, action="sell")])

    assert http.calls == []


def test_of_two_refused_legs_the_first_in_leg_order_is_raised(client: Client, http: HttpMock):
    legs = [contract_leg(expiration_date="2026-1-2"), REFUSED_ID]

    with pytest.raises(ValueError, match=r"expiration_date") as raised:
        resolve(client, legs)

    assert "option_id" not in str(raised.value)
    assert http.calls == []


# The request path's send gate, set by each lookup's request


@pytest.mark.parametrize(
    "spread", [mixed_legs(), id_legs(), contract_legs()], ids=["mixed", "by-id", "contract"]
)
def test_each_legs_send_runs_gated_and_the_gate_is_left_clear(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    spread: list[dict[str, object]],
):
    answer_contract_lookups(http)
    answer_by_id(http, OPTION_ID)
    answer_by_id(http, SECOND_ID)

    with caplog.at_level(logging.DEBUG, logger="httpx2"):
        resolve(client, spread)

    assert SENDING.get() is False
    httpx2_messages = [r.getMessage() for r in caplog.records if r.name.startswith("httpx2")]
    assert len(httpx2_messages) == len(http.calls)
    assert [m for m in httpx2_messages if OPTION_ID in m or SECOND_ID in m] == []


def test_a_failed_spread_leaves_the_gate_clear(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID, status=404, json={"detail": "Not found."})

    with pytest.raises(OptionNotFoundError):
        resolve(client, mixed_legs())

    assert SENDING.get() is False


# Failures during the requests


def test_a_first_leg_transport_failure_sends_one_request(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, body=httpx2.ConnectError("synthetic"))

    with pytest.raises(ConnectionFailedError):
        resolve(client, contract_legs())

    assert requests(http) == [INSTRUMENT_READ]


def test_a_second_legs_by_id_404_becomes_option_not_found(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID, status=404, json={"detail": "Not found."})

    with pytest.raises(OptionNotFoundError) as raised:
        resolve(client, mixed_legs())

    assert raised.value.option_id == SECOND_ID
    assert requests(http) == [INSTRUMENT_READ, search(STRIKE), by_id_read(SECOND_ID)]


def test_a_later_legs_search_failure_stops_after_its_request(client: Client, http: HttpMock):
    answer_instrument(http)
    answer_search(http, STRIKE)
    answer_search(http, SECOND_STRIKE, body=httpx2.ConnectError("synthetic"))

    with pytest.raises(ConnectionFailedError):
        resolve(client, contract_legs())

    assert requests(http) == CONTRACT_LOOKUPS


# An opening leg by id on an option that isn't active. The states other than "active" are
# synthetic: every captured option record is "active".

MIXED_READS = [INSTRUMENT_READ, search(STRIKE), by_id_read(SECOND_ID)]


def opening_mixed_legs() -> list[dict[str, object]]:
    """A contract leg, then a leg by id that opens a position on the second option."""
    return [contract_leg(), id_leg(SECOND_ID, action="sell", effect="open")]


def test_an_inactive_first_opening_id_leg_stops_before_the_second_legs_read(
    client: Client, http: HttpMock
):
    answer_by_id(http, OPTION_ID, json={**option_record(), "state": "inactive"})
    answer_by_id(http, SECOND_ID)

    with pytest.raises(InactiveOptionError) as raised:
        resolve(client, [id_leg(effect="open"), id_leg(SECOND_ID, action="sell", effect="open")])

    assert raised.value.option_id == OPTION_ID
    assert requests(http) == [by_id_read(OPTION_ID)]


def test_an_inactive_opening_id_leg_after_a_contract_leg_is_refused_after_its_read(
    client: Client, http: HttpMock
):
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID, json={**second_record(), "state": "expired"})

    with pytest.raises(InactiveOptionError) as raised:
        resolve(client, opening_mixed_legs())

    assert raised.value.option_id == SECOND_ID
    assert requests(http) == MIXED_READS


def test_an_opening_id_leg_without_state_raises_incomplete_response(client: Client, http: HttpMock):
    record = {name: value for name, value in second_record().items() if name != "state"}
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID, json=record)

    with pytest.raises(IncompleteResponseError) as raised:
        resolve(client, opening_mixed_legs())

    assert raised.value.field == "state"
    assert requests(http) == MIXED_READS


def test_an_inactive_closing_id_leg_is_resolved(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID, json={**second_record(), "state": "expired"})

    found = resolve(client, [contract_leg(), id_leg(SECOND_ID, action="sell", effect="close")])

    assert [option.id for option in found] == [OPTION_ID, SECOND_ID]
    assert requests(http) == MIXED_READS


def test_an_id_leg_with_an_effect_other_than_close_gets_the_opening_rule(
    client: Client, http: HttpMock
):
    # "OPEN" is neither "open" nor "close": spread_order refuses it, so only legs built in
    # code carry it.
    legs = legs_of(mixed_legs())
    legs = (legs[0], dataclasses.replace(legs[1], position_effect="OPEN"))
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID, json={**second_record(), "state": "inactive"})

    with pytest.raises(InactiveOptionError):
        client._run(resolve_spread_legs(client._state, legs))

    assert requests(http) == MIXED_READS


# The found-option checks


def option(**fields: Any) -> OptionInstrument:
    return build(OptionInstrument, {**option_record(), **fields})


def test_two_legs_finding_the_same_option_are_refused_naming_both():
    legs = legs_of(mixed_legs())

    with pytest.raises(ValueError, match=r"^spread\[0\] and spread\[1\] name the same option; "):
        check_distinct_options(legs, [option(), option(id=OPTION_ID.upper())])


def test_distinct_found_options_pass():
    check_distinct_options(legs_of(mixed_legs()), [option(), option(id=SECOND_ID)])


def test_a_found_option_without_an_id_is_an_incomplete_response():
    record = option_record()
    del record["id"]

    with pytest.raises(IncompleteResponseError) as raised:
        check_distinct_options(legs_of(mixed_legs()), [option(), build(OptionInstrument, record)])

    assert raised.value.field == "id"


def test_found_option_urls_are_read_in_leg_order():
    assert found_option_urls([option(url=SECOND_URL), option()]) == [SECOND_URL, OPTION_URL]


def test_a_found_option_without_a_url_is_an_incomplete_response():
    record = option_record()
    del record["url"]

    with pytest.raises(IncompleteResponseError) as raised:
        found_option_urls([option(), build(OptionInstrument, record)])

    assert raised.value.field == "url"
    assert OPTION_ID not in str(raised.value)
