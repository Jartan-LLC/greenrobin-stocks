"""The two-pass leg resolver (SP-4) and the found-option checks (SP-5, SP-7's narrowing).

The resolver runs through the harness client's ``_run`` on both drivers over the real
lookups. Its close and forwarding cases wrap the real ``find_option``, so the wrapper sees
whether its lookup was closed while suspended; nothing else is stubbed.
"""

import logging
from collections.abc import Generator
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    IncompleteResponseError,
    OptionInstrument,
    OptionNotFoundError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._option_orders import _placement
from greenrobin_stocks._option_orders._placement import ContractTarget, IdTarget
from greenrobin_stocks._option_orders._spreads import resolution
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
)

pytestmark = pytest.mark.unit

Target = ContractTarget | IdTarget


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


@pytest.fixture
def closed(monkeypatch: pytest.MonkeyPatch) -> list[Target]:
    """The targets whose real lookup was closed while suspended, in closing order."""
    real = _placement.find_option
    record: list[Target] = []

    def wrapper(state: ClientState, target: Target) -> Routine[OptionInstrument]:
        try:
            return (yield from real(state, target))
        except GeneratorExit:
            record.append(target)
            raise

    monkeypatch.setattr(resolution, "find_option", wrapper)
    return record


def resolve(client: Client, spread: list[dict[str, object]]) -> list[OptionInstrument]:
    return client._run(resolve_spread_legs(client._state, legs_of(spread)))


# Pass 2: each leg's requests, in leg order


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


# Pass 1: a refused leg sends nothing for any leg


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
def test_a_refused_last_leg_sends_nothing_and_closes_the_primed_first(
    client: Client,
    http: HttpMock,
    closed: list[Target],
    spread: list[dict[str, object]],
    error: type[Exception],
):
    legs = legs_of(spread)

    with pytest.raises(error) as raised:
        client._run(resolve_spread_legs(client._state, legs))

    assert type(raised.value) is error
    assert http.calls == []
    assert closed == [legs[0].target]


@pytest.mark.parametrize("bad", [REFUSED_CONTRACT, REFUSED_ID], ids=["contract-date", "id-form"])
def test_a_refused_first_leg_sends_nothing_and_closes_the_primed_later_leg(
    client: Client, http: HttpMock, closed: list[Target], bad: dict[str, object]
):
    legs = legs_of([bad, contract_leg(SECOND_STRIKE, action="sell")])

    with pytest.raises(ValueError, match=r"expiration_date|option_id"):
        client._run(resolve_spread_legs(client._state, legs))

    assert http.calls == []
    assert closed == [legs[1].target]


def test_of_two_refused_legs_the_first_in_leg_order_is_raised(client: Client, http: HttpMock):
    legs = [contract_leg(expiration_date="2026-1-2"), REFUSED_ID]

    with pytest.raises(ValueError, match=r"expiration_date") as raised:
        resolve(client, legs)

    assert "option_id" not in str(raised.value)
    assert http.calls == []


# The request path's send gate, set by each lookup before its first effect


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


# Failures in pass 2


def test_a_first_leg_transport_failure_sends_one_request_and_closes_the_second(
    client: Client, http: HttpMock, closed: list[Target]
):
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, body=httpx2.ConnectError("synthetic"))
    legs = legs_of(contract_legs())

    with pytest.raises(ConnectionFailedError):
        client._run(resolve_spread_legs(client._state, legs))

    assert requests(http) == [INSTRUMENT_READ]
    assert closed == [legs[1].target]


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


# Closing the resolver


def test_closing_the_resolver_at_its_first_effect_closes_every_lookup_in_leg_order(
    client: Client, http: HttpMock, closed: list[Target]
):
    legs = legs_of(contract_legs())
    routine = resolve_spread_legs(client._state, legs)
    next(routine)

    routine.close()

    assert closed == [legs[0].target, legs[1].target]
    assert http.calls == []


def test_a_lookup_finishing_without_an_effect_keeps_its_result(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    real = _placement.find_option
    ready = build(OptionInstrument, option_record())

    def stand_in(state: ClientState, target: Target) -> Generator[Any, object, OptionInstrument]:
        if isinstance(target, IdTarget) and target.option_id == OPTION_ID:
            yield from ()
            return ready
        return (yield from real(state, target))

    monkeypatch.setattr(resolution, "find_option", stand_in)
    answer_by_id(http, SECOND_ID)

    found = resolve(client, id_legs())

    assert found[0] is ready
    assert found[1].id == SECOND_ID
    assert requests(http) == [by_id_read(SECOND_ID)]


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
