"""The leg-underlying rule: behaviour only.

The rule runs through the harness's ``run_routine`` on both drivers; no case uses an index
symbol. A stock spread with a leg by id reads the symbol's instrument once; an instrument with
no tradable chain raises ``NoTradableChainError`` before any leg is compared.
"""

import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import Client, NoTradableChainError
from greenrobin_stocks._option_orders._placement import ContractTarget, IdTarget
from greenrobin_stocks._option_orders._spreads.legs import LegTarget, SpreadLeg
from greenrobin_stocks._option_orders._spreads.underlying import check_leg_underlyings
from greenrobin_stocks._options import CheckedContract, FoundOption
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.option_orders.spreads.support import (
    INSTRUMENT_READ,
    INSTRUMENTS,
    answer_instrument,
    foreign_record,
    found_option,
    instrument_page,
    option_record,
    requests,
    second_record,
)

pytestmark = pytest.mark.unit


def run(client: Client, id_legs: list[tuple[int, FoundOption]]) -> None:
    """Run the rule on legs by id, each at its position with its found option."""
    legs = [SpreadLeg(index, IdTarget(found.id), "open", "buy", 1) for index, found in id_legs]
    options = [found for _, found in id_legs]
    run_routine(client, check_leg_underlyings(client._state, "AAPL", legs, options))


def test_no_id_leg_passes_with_no_request(client: Client, http: HttpMock):
    run(client, [])

    assert http.calls == []


def test_id_legs_on_the_symbols_tradable_chain_pass_after_one_instrument_read(
    client: Client, http: HttpMock
):
    answer_instrument(http)

    run(client, [(0, found_option(option_record())), (1, found_option(second_record()))])

    assert requests(http) == [INSTRUMENT_READ]


def test_an_id_leg_of_another_chain_is_refused_naming_it_and_both_symbols(
    client: Client, http: HttpMock
):
    answer_instrument(http)

    with pytest.raises(ValueError, match=r"^spread\[1\] ") as raised:
        run(client, [(0, found_option(option_record())), (1, found_option(foreign_record()))])

    assert type(raised.value) is ValueError
    assert "'MSFT'" in str(raised.value)
    assert "'AAPL'" in str(raised.value)
    assert requests(http) == [INSTRUMENT_READ]


def test_the_first_offending_leg_is_named(client: Client, http: HttpMock):
    answer_instrument(http)

    with pytest.raises(ValueError, match=r"^spread\[2\] "):
        run(client, [(2, found_option(foreign_record())), (3, found_option(foreign_record()))])


def test_an_absent_chain_id_is_refused(client: Client, http: HttpMock):
    answer_instrument(http)
    record = option_record()
    del record["chain_id"]

    with pytest.raises(ValueError, match=r"^spread\[0\] .*'AAPL'"):
        run(client, [(0, found_option(record))])

    assert requests(http) == [INSTRUMENT_READ]


def test_a_leg_by_contract_is_not_checked(client: Client, http: HttpMock):
    answer_instrument(http)
    contract = CheckedContract(datetime.date(2026, 1, 2), Decimal("122.5555"), "call")
    legs: list[SpreadLeg[LegTarget]] = [
        SpreadLeg(0, ContractTarget("AAPL", contract), "open", "buy", 1),
        SpreadLeg(1, IdTarget(option_record()["id"]), "open", "sell", 1),
    ]

    run_routine(
        client,
        check_leg_underlyings(
            client._state,
            "AAPL",
            legs,
            [found_option(foreign_record()), found_option(option_record())],
        ),
    )

    assert requests(http) == [INSTRUMENT_READ]


def answer_chainless_instrument(http: HttpMock) -> None:
    """Answer the AAPL instrument read with a null ``tradable_chain_id``."""
    page = instrument_page()
    page["results"][0]["tradable_chain_id"] = None
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page)


def test_id_legs_on_an_instrument_with_no_tradable_chain_raise_for_the_symbol(
    client: Client, http: HttpMock
):
    answer_chainless_instrument(http)

    with pytest.raises(NoTradableChainError) as raised:
        run(client, [(0, found_option(option_record())), (1, found_option(second_record()))])

    assert type(raised.value) is NoTradableChainError
    assert raised.value.symbol == "AAPL"
    assert requests(http) == [INSTRUMENT_READ]


def test_an_id_leg_off_the_chain_on_an_instrument_with_no_tradable_chain_raises_for_the_symbol(
    client: Client, http: HttpMock
):
    answer_chainless_instrument(http)

    with pytest.raises(NoTradableChainError) as raised:
        run(client, [(0, found_option(foreign_record())), (1, found_option(option_record()))])

    assert type(raised.value) is NoTradableChainError
    assert raised.value.symbol == "AAPL"
    assert requests(http) == [INSTRUMENT_READ]
