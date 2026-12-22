# pyright: reportUnnecessaryTypeIgnoreComment=true
"""Strict type checking reads the profitability finder's keywords from ``ProfitabilityKeywords``.

``make check`` runs pyright over this file. The rule enabled above makes an ignore that
suppresses nothing an error, so if pyright stopped refusing the unknown keyword or the
wrong value type below, it would fail on that ignore. Each call also runs, so the refusal
pyright reports is the one the finder raises.
"""

import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import Client, NoTradableChain, QuotedOption, UnknownSymbol
from tests.conftest import HttpMock
from tests.options.quotes.fixtures import OPTION_ID
from tests.options.quotes.profitability_support import answer_committed, committed_entry, ids_of

pytestmark = pytest.mark.unit


def test_every_keyword_of_its_type_is_accepted(client: Client, http: HttpMock):
    answer_committed(http, committed_entry(chance_of_profit_long="0.3"))

    results: list[QuotedOption | UnknownSymbol | NoTradableChain] = (
        client.find_options_by_specific_profitability(
            "AAPL",
            expiration_date=datetime.date(2026, 1, 2),
            strike_price=None,
            option_type=None,
            type_profit="chance_of_profit_long",
            profit_floor=Decimal("0.2"),
            profit_ceiling="0.4",
        )
    )

    assert ids_of(results) == [OPTION_ID]


def test_an_unknown_keyword_is_refused(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="typeProfit"):
        client.find_options_by_specific_profitability(
            "AAPL",
            typeProfit="chance_of_profit_long",  # pyright: ignore[reportCallIssue]
        )

    assert http.calls == []


def test_a_float_bound_is_refused(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="profit_floor"):
        client.find_options_by_specific_profitability(
            "AAPL",
            profit_floor=0.5,  # pyright: ignore[reportArgumentType]
        )

    assert http.calls == []


def test_a_type_profit_outside_its_two_values_is_refused(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match="type_profit"):
        client.find_options_by_specific_profitability(
            "AAPL",
            type_profit="chance",  # pyright: ignore[reportArgumentType]
        )

    assert http.calls == []
