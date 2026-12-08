"""The company reads' public surface.

The convention checker, parity of the two clients, annotations, exports and docstrings, and
the read-only ``Fundamentals.symbol``. Each check names the company reads' members only.
"""

import dataclasses
import inspect
from typing import Literal

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    Earnings,
    Fundamentals,
    NewsArticle,
    OptionEvent,
    RatingOverview,
    Split,
    StockHistoricalSeries,
    UnknownSymbol,
)
from greenrobin_stocks._market_data import _company
from greenrobin_stocks._market_data._company.fundamentals import FUNDAMENTALS_BATCH
from greenrobin_stocks._market_data._company.historicals import HISTORICALS_BATCH
from greenrobin_stocks._market_data._company.models import fundamentals_with_symbol
from greenrobin_stocks._market_data._lookups.quotes import QUOTES_BATCH
from greenrobin_stocks._models.base import build
from tests.convention import assert_follows_convention
from tests.market_data.company.fixtures import fundamentals

pytestmark = pytest.mark.unit

EXPORTS = [
    "Fundamentals",
    "StockHistoricalSeries",
    "StockHistoricalBar",
    "RatingOverview",
    "RatingSummary",
    "Rating",
    "OptionEvent",
    "Earnings",
    "EarningsEps",
    "EarningsReport",
    "EarningsCall",
    "NewsArticle",
    "Split",
]
RESULTS: dict[str, object] = {
    "get_fundamentals": list[Fundamentals | UnknownSymbol],
    "get_stock_historicals": list[StockHistoricalSeries | UnknownSymbol],
    "get_ratings": RatingOverview,
    "get_events": list[OptionEvent],
    "get_earnings": list[Earnings],
    "get_news": list[NewsArticle],
    "get_splits": list[Split],
}
METHODS = list(RESULTS)
CLIENTS = (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient)


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("mixin", [_company.SyncMethods, _company.AsyncMethods])
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_on_both_clients(name: str):
    sync_method = getattr(greenrobin_stocks.Client, name)
    async_method = getattr(greenrobin_stocks.AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert inspect.iscoroutinefunction(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert "info" not in inspect.signature(sync_method).parameters
    assert inspect.getdoc(sync_method)
    assert inspect.getdoc(async_method)


@pytest.mark.parametrize(("name", "result"), RESULTS.items())
def test_each_method_is_annotated_with_its_result(name: str, result: object):
    for client_class in CLIENTS:
        assert inspect.signature(getattr(client_class, name)).return_annotation == result


@pytest.mark.parametrize(
    "name", ["get_ratings", "get_events", "get_earnings", "get_news", "get_splits"]
)
def test_each_one_symbol_read_takes_symbol(name: str):
    for client_class in CLIENTS:
        parameters = inspect.signature(getattr(client_class, name)).parameters
        assert list(parameters) == ["self", "symbol"]
        assert parameters["symbol"].annotation is str


def test_the_batched_reads_take_input_symbols():
    for client_class in CLIENTS:
        for name in ("get_fundamentals", "get_stock_historicals"):
            parameters = inspect.signature(getattr(client_class, name)).parameters
            assert list(parameters)[:2] == ["self", "input_symbols"]
            assert parameters["input_symbols"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD


def test_the_historicals_options_are_keyword_only_with_the_3_4_16_defaults():
    expected = {
        "interval": ("hour", Literal["5minute", "10minute", "hour", "day", "week"]),
        "span": ("week", Literal["day", "week", "month", "3month", "year", "5year"]),
        "bounds": ("regular", Literal["regular", "extended", "trading"]),
    }
    for client_class in CLIENTS:
        parameters = inspect.signature(client_class.get_stock_historicals).parameters
        assert list(parameters) == ["self", "input_symbols", *expected]
        for name, (default, annotation) in expected.items():
            assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
            assert parameters[name].default == default
            assert parameters[name].annotation == annotation


@pytest.mark.parametrize(
    ("name", "phrase"),
    [
        ("get_fundamentals", f"with two requests for up to {FUNDAMENTALS_BATCH} of them"),
        ("get_fundamentals", f"One quotes request per {QUOTES_BATCH} symbols"),
        (
            "get_fundamentals",
            f"one fundamentals request per {FUNDAMENTALS_BATCH} known instruments",
        ),
        ("get_stock_historicals", f"with one request per {HISTORICALS_BATCH} symbols"),
        ("get_stock_historicals", f"one quotes request per {QUOTES_BATCH} of them"),
    ],
)
def test_the_batched_reads_docstrings_state_the_batch_sizes(name: str, phrase: str):
    doc = inspect.getdoc(getattr(greenrobin_stocks.Client, name)) or ""
    assert phrase in " ".join(doc.split())


def test_the_models_are_exported_in_the_listed_order():
    assert [name for name in _company.__all__ if name in EXPORTS] == EXPORTS
    assert [name for name in greenrobin_stocks.__all__ if name in EXPORTS] == EXPORTS


@pytest.mark.parametrize("name", EXPORTS)
def test_each_model_is_reachable_from_the_package_and_documented(name: str):
    cls = getattr(_company, name)

    assert getattr(greenrobin_stocks, name) is cls
    doc = inspect.getdoc(cls)
    assert doc
    assert "Attributes:" in doc
    assert ".raw" in doc


def test_the_fundamentals_symbol_is_documented():
    assert inspect.getdoc(Fundamentals.symbol)


# The symbol asked, beside an unchanged payload


def test_the_fundamentals_symbol_reads_the_symbol_asked_and_raw_is_the_payload():
    payload = fundamentals()

    record = fundamentals_with_symbol(payload, "AAPL")

    assert record.symbol == "AAPL"
    assert record.raw is payload
    assert "symbol" not in record.raw
    assert payload == fundamentals()


def test_the_fundamentals_symbol_of_a_model_built_otherwise_names_the_cause():
    record = build(Fundamentals, fundamentals())

    with pytest.raises(AttributeError, match=r"^Fundamentals\.symbol is set only on a model"):
        _ = record.symbol


@pytest.mark.parametrize("name", ["symbol", "pe_ratio"])
def test_assigning_to_a_fundamentals_record_raises(name: str):
    record = fundamentals_with_symbol(fundamentals(), "AAPL")

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(record, name, "MSFT")

    assert record.symbol == "AAPL"
