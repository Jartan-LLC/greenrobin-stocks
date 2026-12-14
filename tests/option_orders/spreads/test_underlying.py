"""The leg-underlying rule: behaviour only.

The rule runs through the harness's ``run_routine`` on both drivers; no case uses an index
symbol.
"""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client, OptionInstrument
from greenrobin_stocks._models.base import build
from greenrobin_stocks._option_orders._placement import ContractTarget, IdTarget
from greenrobin_stocks._option_orders._spreads.legs import LegTarget, SpreadLeg
from greenrobin_stocks._option_orders._spreads.underlying import check_leg_underlyings
from greenrobin_stocks._options import CheckedContract, FoundOption
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.option_orders.spreads.support import (
    foreign_record,
    option_record,
    second_record,
)

pytestmark = pytest.mark.unit


def option(record: dict[str, Any]) -> FoundOption:
    return FoundOption(build(OptionInstrument, record), record["id"], record["url"])


def run(client: Client, id_legs: list[tuple[int, FoundOption]]) -> None:
    """Run the rule on legs by id, each at its position with its found option."""
    legs = [SpreadLeg(index, IdTarget(found.id), "open", "buy", 1) for index, found in id_legs]
    options = [found for _, found in id_legs]
    run_routine(client, check_leg_underlyings(client._state, "AAPL", legs, options))


def test_no_id_leg_passes_with_no_request(client: Client, http: HttpMock):
    run(client, [])

    assert http.calls == []


def test_id_legs_of_the_spreads_symbol_pass_with_no_request(client: Client, http: HttpMock):
    run(client, [(0, option(option_record())), (1, option(second_record()))])

    assert http.calls == []


def test_an_id_leg_of_another_symbol_is_refused_naming_it_and_both_symbols(
    client: Client, http: HttpMock
):
    with pytest.raises(ValueError, match=r"^spread\[1\] ") as raised:
        run(client, [(0, option(option_record())), (1, option(foreign_record()))])

    assert type(raised.value) is ValueError
    assert "'MSFT'" in str(raised.value)
    assert "'AAPL'" in str(raised.value)
    assert http.calls == []


def test_the_first_offending_leg_is_named(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^spread\[2\] "):
        run(client, [(2, option(foreign_record())), (3, option(foreign_record()))])


def test_an_absent_chain_symbol_is_refused(client: Client, http: HttpMock):
    record = option_record()
    del record["chain_symbol"]

    with pytest.raises(ValueError, match=r"^spread\[0\] .*'AAPL'"):
        run(client, [(0, option(record))])

    assert http.calls == []


def test_a_leg_by_contract_is_not_checked(client: Client, http: HttpMock):
    contract = CheckedContract(datetime.date(2026, 1, 2), Decimal("122.5555"), "call")
    legs: list[SpreadLeg[LegTarget]] = [
        SpreadLeg(0, ContractTarget("AAPL", contract), "open", "buy", 1),
        SpreadLeg(1, IdTarget(option_record()["id"]), "open", "sell", 1),
    ]

    run_routine(
        client,
        check_leg_underlyings(
            client._state, "AAPL", legs, [option(foreign_record()), option(option_record())]
        ),
    )

    assert http.calls == []
