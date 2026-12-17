"""The markets' public surface: signatures, parity, exports, the exception and docstrings."""

import datetime
import inspect
from typing import Literal

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    EquityOptionsExtendedHours,
    GreenrobinStocksError,
    IndexOptionsExtendedHours,
    Market,
    MarketHours,
    Mover,
    MoverPriceMovement,
    UnknownMarketError,
)
from greenrobin_stocks._market_data import _markets
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

DAY = str | datetime.date
# Each method's parameters after ``self`` with their annotations, and its return annotation.
SIGNATURES: dict[str, tuple[dict[str, object], object]] = {
    "get_markets": ({}, list[Market]),
    "get_market_today_hours": ({"market": str}, MarketHours),
    "get_market_next_open_hours": ({"market": str}, MarketHours),
    "get_market_hours": ({"market": str, "date": DAY}, MarketHours),
    "get_market_next_open_hours_after_date": ({"market": str, "date": DAY}, MarketHours),
    "get_top_movers_sp500": ({"direction": Literal["up", "down"]}, list[Mover]),
}
EXPORTS = [
    Market,
    MarketHours,
    IndexOptionsExtendedHours,
    EquityOptionsExtendedHours,
    Mover,
    MoverPriceMovement,
    UnknownMarketError,
]
MIXINS = [_markets.SyncMethods, _markets.AsyncMethods]


@pytest.mark.parametrize("name", SIGNATURES)
@pytest.mark.parametrize("mixin", MIXINS, ids=["sync", "async"])
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


def test_the_mixins_define_exactly_the_six_methods():
    for mixin in MIXINS:
        own = {name for name in vars(mixin) if not name.startswith("_")}
        assert own == set(SIGNATURES)


@pytest.mark.parametrize("name", SIGNATURES)
def test_each_method_has_its_signature_on_both_clients(name: str):
    parameters, result = SIGNATURES[name]
    sync_method = getattr(greenrobin_stocks.Client, name)
    async_method = getattr(greenrobin_stocks.AsyncClient, name)
    signature = inspect.signature(sync_method)

    assert inspect.signature(async_method) == signature
    assert inspect.iscoroutinefunction(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert list(signature.parameters) == ["self", *parameters]
    for parameter in list(signature.parameters.values())[1:]:
        assert parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        assert parameter.default is inspect.Parameter.empty
        assert parameter.annotation == parameters[parameter.name]
    assert signature.return_annotation == result
    assert inspect.getdoc(sync_method)
    assert inspect.getdoc(async_method)


def test_the_seven_classes_are_exported_in_the_contract_order():
    names = [cls.__name__ for cls in EXPORTS]

    assert _markets.__all__ == names
    exported = greenrobin_stocks.__all__
    positions = [exported.index(name) for name in names]
    assert positions == sorted(positions)
    for cls in EXPORTS:
        assert getattr(greenrobin_stocks, cls.__name__) is cls
        assert getattr(_markets, cls.__name__) is cls


def test_every_class_is_documented():
    for cls in EXPORTS:
        assert inspect.getdoc(cls), cls.__name__


def test_unknown_market_error_derives_from_the_library_base_only():
    assert UnknownMarketError.__bases__ == (GreenrobinStocksError,)


def test_unknown_market_error_names_the_market_and_where_to_find_valid_ones():
    error = UnknownMarketError("XNYZ")

    message = "Robinhood lists no market with the MIC 'XNYZ': get_markets lists the valid ones"
    assert error.market == "XNYZ"
    assert error.args == (message,)
    assert str(error) == message
