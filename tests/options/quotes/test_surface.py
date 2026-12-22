"""The market-data and finder methods' surface on both clients."""

import datetime
import inspect
from decimal import Decimal
from inspect import Parameter
from typing import Literal, Unpack

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    NoTradableChain,
    OptionQuote,
    ProfitabilityKeywords,
    QuotedOption,
    UnknownSymbol,
)
from greenrobin_stocks._market_data import Symbols
from greenrobin_stocks._options import _quotes
from tests.convention import assert_follows_convention
from tests.docstring_raises import entries

pytestmark = pytest.mark.unit

POSITIONAL = Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = Parameter.KEYWORD_ONLY
STRIKE = Decimal | str | int
OPTION_TYPE = Literal["call", "put"]
REQUIRED = Parameter.empty
FINDS = list[QuotedOption | UnknownSymbol | NoTradableChain]
# Each method's parameters after self, as (name, kind, default, annotation), and its result.
METHODS: dict[str, tuple[list[tuple[str, object, object, object]], object]] = {
    "get_option_market_data_by_id": ([("option_id", POSITIONAL, REQUIRED, str)], OptionQuote),
    "get_option_market_data": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("expiration_date", POSITIONAL, REQUIRED, str | datetime.date),
            ("strike_price", POSITIONAL, REQUIRED, STRIKE),
            ("option_type", POSITIONAL, REQUIRED, OPTION_TYPE),
        ],
        list[OptionQuote | UnknownSymbol],
    ),
    "find_options_by_expiration": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("expiration_date", POSITIONAL, REQUIRED, str | datetime.date),
            ("option_type", KEYWORD, None, OPTION_TYPE | None),
        ],
        FINDS,
    ),
    "find_options_by_strike": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("strike_price", POSITIONAL, REQUIRED, STRIKE),
            ("option_type", KEYWORD, None, OPTION_TYPE | None),
        ],
        FINDS,
    ),
    "find_options_by_expiration_and_strike": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("expiration_date", POSITIONAL, REQUIRED, str | datetime.date),
            ("strike_price", POSITIONAL, REQUIRED, STRIKE),
            ("option_type", KEYWORD, None, OPTION_TYPE | None),
        ],
        FINDS,
    ),
    "find_options_by_specific_profitability": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("options", Parameter.VAR_KEYWORD, REQUIRED, Unpack[ProfitabilityKeywords]),
        ],
        FINDS,
    ),
}


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("mixin", [_quotes.SyncMethods, _quotes.AsyncMethods])
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_on_both_clients(name: str):
    sync_method = getattr(Client, name)
    async_method = getattr(AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert inspect.iscoroutinefunction(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert inspect.getdoc(sync_method)
    assert inspect.getdoc(async_method)


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_the_contract_parameters_and_result(name: str):
    parameters, result = METHODS[name]
    signature = inspect.signature(getattr(Client, name))

    assert [(p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()][
        1:
    ] == parameters
    assert "info" not in signature.parameters
    assert signature.return_annotation == result


@pytest.mark.parametrize("name", [name for name, (_, result) in METHODS.items() if result == FINDS])
def test_each_finder_names_the_chainless_marker_and_no_longer_raises_for_it(name: str):
    method = getattr(Client, name)

    doc = inspect.getdoc(method) or ""
    returns = doc[doc.index("Returns:") : doc.index("Raises:")]

    assert "NoTradableChainError" not in entries(method)
    assert "``NoTradableChain``" in returns


def test_the_contract_read_still_raises_for_a_ticker_without_a_chain():
    assert "NoTradableChainError" in entries(Client.get_option_market_data)


@pytest.mark.parametrize("cls", [OptionQuote, QuotedOption, NoTradableChain, ProfitabilityKeywords])
def test_each_export_is_documented(cls: type):
    assert inspect.getdoc(cls)


def test_the_keyword_class_has_six_optional_keys_typed_as_their_checks_accept():
    assert ProfitabilityKeywords.__required_keys__ == frozenset()
    assert ProfitabilityKeywords.__annotations__ == {
        "expiration_date": str | datetime.date | None,
        "strike_price": STRIKE | None,
        "option_type": OPTION_TYPE | None,
        "type_profit": Literal["chance_of_profit_short", "chance_of_profit_long"],
        "profit_floor": STRIKE,
        "profit_ceiling": STRIKE,
    }
    assert ProfitabilityKeywords.__optional_keys__ == set(ProfitabilityKeywords.__annotations__)
