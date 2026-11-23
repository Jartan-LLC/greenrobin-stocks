"""The market-data and finder methods' surface on both clients."""

import datetime
import inspect
import re
from decimal import Decimal
from inspect import Parameter
from pathlib import Path
from typing import Literal, Unpack

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    OptionQuote,
    ProfitabilityKeywords,
    QuotedOption,
    UnknownSymbol,
)
from greenrobin_stocks._market_data import Symbols
from greenrobin_stocks._options import _quotes
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

POSITIONAL = Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = Parameter.KEYWORD_ONLY
STRIKE = Decimal | str | int
REQUIRED = Parameter.empty
FINDS = list[QuotedOption | UnknownSymbol]
# Each method's parameters after self, as (name, kind, default, annotation), and its result.
METHODS: dict[str, tuple[list[tuple[str, object, object, object]], object]] = {
    "get_option_market_data_by_id": ([("option_id", POSITIONAL, REQUIRED, str)], OptionQuote),
    "get_option_market_data": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("expiration_date", POSITIONAL, REQUIRED, str | datetime.date),
            ("strike_price", POSITIONAL, REQUIRED, STRIKE),
            ("option_type", POSITIONAL, REQUIRED, str),
        ],
        list[OptionQuote | UnknownSymbol],
    ),
    "find_options_by_expiration": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("expiration_date", POSITIONAL, REQUIRED, str | datetime.date),
            ("option_type", KEYWORD, None, str | None),
        ],
        FINDS,
    ),
    "find_options_by_strike": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("strike_price", POSITIONAL, REQUIRED, STRIKE),
            ("option_type", KEYWORD, None, str | None),
        ],
        FINDS,
    ),
    "find_options_by_expiration_and_strike": (
        [
            ("input_symbols", POSITIONAL, REQUIRED, Symbols),
            ("expiration_date", POSITIONAL, REQUIRED, str | datetime.date),
            ("strike_price", POSITIONAL, REQUIRED, STRIKE),
            ("option_type", KEYWORD, None, str | None),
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
SIZE_RULES = re.compile(r"noqa[^\n]*\b(PLR0911|PLR0912|PLR0913|PLR0915|PLR0917|C901)\b")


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


@pytest.mark.parametrize("cls", [OptionQuote, QuotedOption, ProfitabilityKeywords])
def test_each_export_is_documented(cls: type):
    assert inspect.getdoc(cls)


def test_the_keyword_class_has_six_optional_keys_typed_as_their_checks_accept():
    assert ProfitabilityKeywords.__required_keys__ == frozenset()
    assert ProfitabilityKeywords.__annotations__ == {
        "expiration_date": str | datetime.date | None,
        "strike_price": STRIKE | None,
        "option_type": str | None,
        "type_profit": Literal["chance_of_profit_short", "chance_of_profit_long"],
        "profit_floor": STRIKE,
        "profit_ceiling": STRIKE,
    }
    assert ProfitabilityKeywords.__optional_keys__ == set(ProfitabilityKeywords.__annotations__)


@pytest.mark.parametrize(
    "path", sorted(Path(_quotes.__file__).parent.glob("*.py")), ids=lambda p: p.name
)
def test_no_module_silences_a_size_rule(path: Path):
    assert SIZE_RULES.search(path.read_text(encoding="utf-8")) is None
