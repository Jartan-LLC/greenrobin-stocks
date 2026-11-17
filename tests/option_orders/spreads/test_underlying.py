"""The leg-underlying rule (SP-6): behaviour only, so the index branch can replace its body.

The rule runs through the harness client's ``_run`` on both drivers; no case uses an index
symbol (PD-8).
"""

import inspect
from typing import Any

import pytest

from greenrobin_stocks import Client, OptionInstrument
from greenrobin_stocks._models.base import build
from greenrobin_stocks._option_orders import _spreads
from greenrobin_stocks._option_orders._spreads import underlying
from greenrobin_stocks._option_orders._spreads.underlying import check_leg_underlyings
from tests.conftest import HttpMock
from tests.option_orders.spreads.support import (
    foreign_record,
    option_record,
    second_record,
)

pytestmark = pytest.mark.unit


def option(record: dict[str, Any]) -> OptionInstrument:
    return build(OptionInstrument, record)


def run(client: Client, id_legs: list[tuple[int, OptionInstrument]]) -> None:
    client._run(check_leg_underlyings(client._state, "AAPL", id_legs))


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


def test_the_rule_is_a_routine_re_imported_by_the_sub_package():
    assert inspect.isgeneratorfunction(underlying.check_leg_underlyings)
    assert _spreads.check_leg_underlyings is underlying.check_leg_underlyings
