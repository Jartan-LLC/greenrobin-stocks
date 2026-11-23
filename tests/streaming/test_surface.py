"""The subscription's public surface: its method, classes and exceptions.

Every assertion is about this slot's own names, or a subset check. The
whole-surface test (``tests/client/test_surface.py``) also checks the method and the
exported classes against the convention, and the two clients' parity, with no edit.
"""

import copy
import importlib
import inspect
import pickle
import pkgutil
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from unittest import mock

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    AsyncQuoteStream,
    Client,
    GreenrobinStocksError,
    QuoteStream,
    QuoteStreamEndedError,
    QuoteStreamError,
    QuoteStreamTimeoutError,
    StockQuoteUpdate,
    UnknownQuoteSymbolsError,
    UnknownSymbolError,
    _streaming,
)
from greenrobin_stocks._core import MAX_MESSAGE_BYTES, REMOVED_NAMES, ClientState
from greenrobin_stocks._market_data import Symbols
from greenrobin_stocks._market_data._lookups.quotes import QUOTES_BATCH
from greenrobin_stocks._models.base import Model, declared_fields
from greenrobin_stocks._streaming.protocol import KEEPALIVE_EVERY, KEEPALIVE_TIMEOUT, SILENT_SECONDS
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

EXPORTS = {
    "QuoteStream": "type",
    "AsyncQuoteStream": "type",
    "StockQuoteUpdate": "model",
    "UnknownQuoteSymbolsError": "exception",
    "QuoteStreamError": "exception",
    "QuoteStreamEndedError": "exception",
    "QuoteStreamTimeoutError": "exception",
}
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


def own_modules() -> list[str]:
    path = _streaming.__path__
    return [_streaming.__name__] + [
        f"{_streaming.__name__}.{info.name}" for info in pkgutil.iter_modules(path)
    ]


# The method on both clients


def test_stream_quotes_is_on_both_clients_with_the_same_one_parameter():
    sync, coroutine = Client.stream_quotes, AsyncClient.stream_quotes

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    for method in (sync, coroutine):
        (receiver, parameter) = inspect.signature(method, eval_str=True).parameters.values()
        assert receiver.name == "self"
        assert parameter.name == "input_symbols"
        assert parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        assert parameter.default is inspect.Parameter.empty
        assert parameter.annotation == Symbols


@pytest.mark.parametrize(
    ("cls", "stream"),
    [
        pytest.param(Client, QuoteStream, id="Client"),
        pytest.param(AsyncClient, AsyncQuoteStream, id="AsyncClient"),
    ],
)
def test_stream_quotes_returns_its_clients_stream_class(
    cls: type[Client] | type[AsyncClient], stream: type
):
    assert inspect.signature(cls.stream_quotes, eval_str=True).return_annotation is stream


@pytest.mark.parametrize("cls", CLIENTS)
def test_stream_quotes_follows_the_convention(cls: type[Client] | type[AsyncClient]):
    assert_follows_convention(cls.stream_quotes)


def test_the_streams_are_iterators_with_their_closing_members():
    assert issubclass(QuoteStream, Iterator)
    assert issubclass(AsyncQuoteStream, AsyncIterator)
    assert not issubclass(QuoteStream, AsyncIterator)
    for name in ("close", "__enter__", "__exit__", "__next__"):
        assert not inspect.iscoroutinefunction(getattr(QuoteStream, name)), name
    for name in ("aclose", "__aenter__", "__aexit__", "__anext__"):
        assert inspect.iscoroutinefunction(getattr(AsyncQuoteStream, name)), name
    for cls in (QuoteStream, AsyncQuoteStream):
        for name in ("close", "aclose"):
            if hasattr(cls, name):
                assert_follows_convention(getattr(cls, name))


# Exports, kinds and the exception base


@pytest.mark.parametrize("name", EXPORTS)
def test_each_own_class_is_exported_from_the_package_through_the_slot(name: str):
    assert name in greenrobin_stocks.__all__
    assert name in _streaming.__all__
    assert getattr(greenrobin_stocks, name) is getattr(_streaming, name)


@pytest.mark.parametrize("name", [n for n, kind in EXPORTS.items() if kind == "exception"])
def test_each_own_exception_derives_from_the_library_base(name: str):
    assert issubclass(getattr(greenrobin_stocks, name), GreenrobinStocksError)


def test_the_unknown_symbols_exception_is_caught_as_unknown_symbol_error():
    assert issubclass(UnknownQuoteSymbolsError, UnknownSymbolError)


COPIES: dict[str, Callable[[UnknownQuoteSymbolsError], UnknownQuoteSymbolsError]] = {
    "pickle": lambda exc: pickle.loads(pickle.dumps(exc)),  # noqa: S301 -- our own bytes
    "copy": copy.copy,
    "deepcopy": copy.deepcopy,
}


@pytest.mark.parametrize("copier", COPIES.values(), ids=list(COPIES))
def test_the_unknown_symbols_exception_survives_pickle_and_copy(
    copier: Callable[[UnknownQuoteSymbolsError], UnknownQuoteSymbolsError],
):
    error = UnknownQuoteSymbolsError(["ZZZZ", "YYYY"])

    copied = copier(error)

    assert type(copied) is UnknownQuoteSymbolsError
    assert str(copied) == (
        "Robinhood doesn't know these symbols, so nothing was subscribed: ZZZZ, YYYY"
    )
    assert copied.args == error.args
    assert (copied.symbols, copied.symbol) == (("ZZZZ", "YYYY"), "ZZZZ")


def test_both_stream_ends_derive_from_the_stream_base_alone():
    assert QuoteStreamError.__bases__ == (GreenrobinStocksError,)
    assert QuoteStreamEndedError.__bases__ == (QuoteStreamError,)
    assert QuoteStreamTimeoutError.__bases__ == (QuoteStreamError,)


def test_the_unknown_symbols_exception_is_no_stream_end():
    assert not issubclass(UnknownQuoteSymbolsError, QuoteStreamError)


def test_the_timeout_is_caught_apart_from_the_ended_exception():
    assert not issubclass(QuoteStreamTimeoutError, QuoteStreamEndedError)
    assert not issubclass(QuoteStreamEndedError, QuoteStreamTimeoutError)


def test_the_ended_exception_carries_sd1s_attributes():
    error = QuoteStreamEndedError("session")

    assert (error.how, error.code, error.reason) == ("session", None, "")
    assert QuoteStreamTimeoutError(150).seconds == 150


def test_the_update_is_a_model_with_sd8s_fields():
    assert issubclass(StockQuoteUpdate, Model)
    assert declared_fields(StockQuoteUpdate) == (
        "symbol",
        "bid_price",
        "bid_size",
        "bid_time",
        "ask_price",
        "ask_size",
        "ask_time",
    )


def test_the_slot_sets_up_no_client_state():
    state = mock.create_autospec(ClientState, instance=True)

    _streaming.construct(state)

    assert state.mock_calls == []
    assert _streaming.CLIENT_DOC == ""


# No name 3.4.16 exported at module level under _streaming


@pytest.mark.parametrize("module", own_modules())
def test_no_module_level_name_under_the_slot_is_a_removed_name(module: str):
    namespace = vars(importlib.import_module(module))
    defined = {
        name
        for name, value in namespace.items()
        if getattr(value, "__module__", module) == module and not name.startswith("__")
    }

    assert defined.isdisjoint(REMOVED_NAMES)
    assert set(EXPORTS).isdisjoint(REMOVED_NAMES)
    assert "stream_quotes" not in REMOVED_NAMES


# What the docstring tells the caller


DOC_STATEMENTS = (
    "The library sets no limit on how many symbols one subscription takes",
    "TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.",
    "ValueError: A symbol is empty after trimming or holds a comma, or the set is empty;",
    "UnknownQuoteSymbolsError: Robinhood doesn't know one or more of the symbols;",
    "holds only what its message carries",
    "The library never reconnects or resubscribes: after a stream ends, subscribe again.",
    "A quiet market isn't an error",
    "``QuoteStreamEndedError`` when",
    "``except QuoteStreamError`` catches the first two",
    f"``QuoteStreamTimeoutError`` when no message of any kind arrives for {SILENT_SECONDS} seconds",
    "``UnreadableFieldError`` for an update whose field can't be read, and the other updates of"
    " its message are lost with it.",
)
SYNC_STOP_STATEMENTS = (
    "Stop the stream with ``close()``, from any thread, or by leaving the ``with`` block",
    "A bare ``for`` loop left early, with ``break`` or an exception, doesn't close the stream",
    "Closing the client doesn't close its streams",
    "close each stream before the client",
)
ASYNC_STOP_STATEMENTS = (
    "Stop the stream with ``aclose()``, from any task, or by leaving the ``async with`` block",
    "cancelling the task awaiting the next update closes the connection",
    "An ``async for`` loop left early doesn't close the stream",
    "close each stream before the client",
)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("statement", DOC_STATEMENTS)
def test_the_docstring_states_the_subscriptions_rules(
    cls: type[Client] | type[AsyncClient], statement: str
):
    doc = inspect.getdoc(cls.stream_quotes) or ""

    assert " ".join(statement.split()) in " ".join(doc.split())


@pytest.mark.parametrize(
    ("cls", "statement"),
    [(Client, statement) for statement in SYNC_STOP_STATEMENTS]
    + [(AsyncClient, statement) for statement in ASYNC_STOP_STATEMENTS],
)
def test_the_docstring_says_how_to_stop(cls: type[Client] | type[AsyncClient], statement: str):
    doc = inspect.getdoc(cls.stream_quotes) or ""

    assert " ".join(statement.split()) in " ".join(doc.split())


# The bounds the prose repeats are the protocol's own

PAGES = Path(__file__).parents[1] / "examples" / "pages"
ERROR_HANDLING_PAGE = PAGES / "error-handling.md"
LIMITATIONS_PAGE = PAGES / "limitations.md"


def test_the_prose_repeats_the_protocols_bounds():
    def flat(text: str) -> str:
        return " ".join(text.split())

    stream_quotes = flat(inspect.getdoc(Client.stream_quotes) or "")
    async_stream_quotes = flat(inspect.getdoc(AsyncClient.stream_quotes) or "")
    timeout = flat(inspect.getdoc(QuoteStreamTimeoutError) or "")
    ended = flat(inspect.getdoc(QuoteStreamEndedError) or "")
    page = flat(ERROR_HANDLING_PAGE.read_text(encoding="utf-8"))
    limitations = flat(LIMITATIONS_PAGE.read_text(encoding="utf-8"))
    mebibytes = MAX_MESSAGE_BYTES // 2**20

    assert f"its own every {KEEPALIVE_EVERY} seconds" in stream_quotes
    assert f"one quotes request per {QUOTES_BATCH} symbols" in stream_quotes
    assert f"arrives for {SILENT_SECONDS} seconds" in stream_quotes
    assert f"arrives for {SILENT_SECONDS} seconds" in async_stream_quotes
    assert f"a {KEEPALIVE_TIMEOUT}-second keepalive timeout" in timeout
    assert f"for `seconds` ({SILENT_SECONDS})" in page
    assert f"a {KEEPALIVE_TIMEOUT}-second keepalive timeout" in page
    assert mebibytes * 2**20 == MAX_MESSAGE_BYTES
    assert f"over the {mebibytes} MiB the library reads" in ended
    assert f"over the {mebibytes} MiB the library reads" in page
    assert f"a message over {mebibytes} MiB ends the stream as `oversized`" in limitations
