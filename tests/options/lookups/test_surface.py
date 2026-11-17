"""AC-002-7: the lookups' public surface on both clients, and the private helpers."""

import inspect
from decimal import Decimal
from inspect import Parameter

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, OptionChain, OptionInstrument
from greenrobin_stocks._options import _lookups
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

POSITIONAL = Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = Parameter.KEYWORD_ONLY
STRIKE = Decimal | str | int
# Each method's parameters after self, as (name, kind, default), and its result.
METHODS: dict[str, tuple[list[tuple[str, object, object]], object]] = {
    "get_chains": ([("symbol", POSITIONAL, Parameter.empty)], OptionChain),
    "find_tradable_options": (
        [
            ("symbol", POSITIONAL, Parameter.empty),
            ("expiration_date", KEYWORD, None),
            ("strike_price", KEYWORD, None),
            ("option_type", KEYWORD, None),
        ],
        list[OptionInstrument],
    ),
    "get_option_instrument_data": (
        [
            ("symbol", POSITIONAL, Parameter.empty),
            ("expiration_date", POSITIONAL, Parameter.empty),
            ("strike_price", POSITIONAL, Parameter.empty),
            ("option_type", POSITIONAL, Parameter.empty),
        ],
        OptionInstrument,
    ),
    "get_option_instrument_data_by_id": (
        [("option_id", POSITIONAL, Parameter.empty)],
        OptionInstrument,
    ),
}
HELPERS: dict[str, tuple[list[tuple[str, object]], object]] = {
    "_id_for_chain": ([("symbol", str)], str),
    "_id_for_option": (
        [
            ("symbol", str),
            ("expiration_date", str),
            ("strike_price", STRIKE),
            ("option_type", str),
        ],
        str,
    ),
    "_id_for_group": ([("symbol", str)], str),
}
EXPORTS = (
    "OptionChain",
    "OptionChainUnderlying",
    "OptionTickSchedule",
    "OptionInstrument",
    "NoTradableChainError",
    "OptionNotFoundError",
    "AmbiguousOptionError",
)


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("mixin", [_lookups.SyncMethods, _lookups.AsyncMethods])
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("name", [*METHODS, *HELPERS])
def test_each_method_and_helper_has_one_signature_on_both_clients(name: str):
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

    assert [(p.name, p.kind, p.default) for p in signature.parameters.values()][1:] == parameters
    assert "info" not in signature.parameters
    assert signature.return_annotation == result


def test_the_strike_takes_the_numeric_input_types():
    for name in ("find_tradable_options", "get_option_instrument_data"):
        annotation = inspect.signature(getattr(Client, name)).parameters["strike_price"].annotation
        assert set(getattr(annotation, "__args__", ())) >= {Decimal, str, int}
        assert float not in getattr(annotation, "__args__", ())


@pytest.mark.parametrize("name", HELPERS)
def test_each_helper_is_private_with_the_contract_signature(name: str):
    parameters, result = HELPERS[name]
    signature = inspect.signature(getattr(Client, name))

    assert name.startswith("_")
    assert [(p.name, p.annotation) for p in signature.parameters.values()][1:] == parameters
    assert all(p.kind is POSITIONAL for p in list(signature.parameters.values())[1:])
    assert signature.return_annotation is result


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_is_documented(name: str):
    cls = getattr(greenrobin_stocks, name)
    assert inspect.getdoc(cls)
