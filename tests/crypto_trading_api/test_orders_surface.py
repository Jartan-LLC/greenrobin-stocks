"""The orders' public surface: their signatures and exports.

Every assertion is about the order methods, models and exceptions, or a subset check. The
whole-surface test (``tests/client/test_surface.py``) also checks the methods against the
convention and the clients' parity.
"""

import datetime
import importlib
import inspect
import re
from decimal import Decimal
from pathlib import Path
from typing import Literal

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    CancelAllError,
    Client,
    ConnectionFailedError,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    CryptoApiOrder,
    CryptoApiOrderConfig,
    CryptoApiOrderConnectionFailedError,
    CryptoApiOrderExecution,
    CryptoApiOrderKeysRefusedError,
    CryptoApiOrderRefusedError,
    CryptoApiOrderRetryLaterError,
    CryptoApiOrderSentError,
    CryptoApiOrderTimeoutError,
    CryptoApiOrderUnexpectedResponseError,
    GreenrobinStocksError,
    IncompleteResponseError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    UnreadableFieldError,
    _crypto_trading_api,
)
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._core.seam import defined_in
from greenrobin_stocks._crypto_trading_api import order_cancels, order_placement, order_reads
from greenrobin_stocks._models.base import Model
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.crypto_trading_api.orders_support import (
    ORDERS_URL,
    PLACEMENT_URL,
    SYMBOL,
    keyed,
    order,
    page,
    serve_account,
    serve_pair,
)
from tests.docstring_raises import entries, raised, text_at

pytestmark = pytest.mark.unit

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD = inspect.Parameter.KEYWORD_ONLY
EMPTY = inspect.Parameter.empty
NUMBER = Decimal | str | int


def positional(name: str, annotation: object) -> tuple[str, inspect._ParameterKind, object, object]:
    return (name, POSITIONAL, EMPTY, annotation)


def keyword(name: str, default: object) -> tuple[str, inspect._ParameterKind, object, object]:
    return (name, KEYWORD, default, str)


AMOUNT_IN = keyword("amount_in", "quantity")
TIME_IN_FORCE = keyword("time_in_force", "gtc")
CLIENT_ORDER_ID = ("client_order_id", KEYWORD, None, str | None)

# The signatures, as ``METHODS`` in test_reads_surface.py, with each parameter's kind and default.
PLACEMENTS: dict[str, tuple[list[tuple[str, inspect._ParameterKind, object, object]], object]] = {
    "order_crypto_api_market": (
        [
            positional("symbol", str),
            positional("quantity", NUMBER),
            positional("side", str),
            CLIENT_ORDER_ID,
        ],
        CryptoApiOrder,
    ),
    "order_crypto_api_limit": (
        [
            positional("symbol", str),
            positional("quantity_or_price", NUMBER),
            positional("side", str),
            positional("limit_price", NUMBER),
            AMOUNT_IN,
            CLIENT_ORDER_ID,
        ],
        CryptoApiOrder,
    ),
    "order_crypto_api_stop_loss": (
        [
            positional("symbol", str),
            positional("quantity_or_price", NUMBER),
            positional("side", str),
            positional("stop_price", NUMBER),
            AMOUNT_IN,
            TIME_IN_FORCE,
            CLIENT_ORDER_ID,
        ],
        CryptoApiOrder,
    ),
    "order_crypto_api_stop_limit": (
        [
            positional("symbol", str),
            positional("quantity_or_price", NUMBER),
            positional("side", str),
            positional("limit_price", NUMBER),
            positional("stop_price", NUMBER),
            AMOUNT_IN,
            TIME_IN_FORCE,
            CLIENT_ORDER_ID,
        ],
        CryptoApiOrder,
    ),
}
TIME_BOUNDS = ("created_at_start", "created_at_end", "updated_at_start", "updated_at_end")
STR_FILTERS = ("symbol", "side", "order_type", "state")
FILTERS = (*TIME_BOUNDS, *STR_FILTERS)
CALLS: dict[str, tuple[list[tuple[str, inspect._ParameterKind, object, object]], object]] = {
    "get_all_crypto_api_orders": (
        [
            *((name, KEYWORD, None, str | datetime.date | None) for name in TIME_BOUNDS),
            ("symbol", KEYWORD, None, str | None),
            ("side", KEYWORD, None, Literal["buy", "sell"] | None),
            (
                "order_type",
                KEYWORD,
                None,
                Literal["limit", "market", "stop_limit", "stop_loss"] | None,
            ),
            (
                "state",
                KEYWORD,
                None,
                Literal["open", "canceled", "partially_filled", "filled", "failed"] | None,
            ),
        ],
        list[CryptoApiOrder],
    ),
    "get_all_open_crypto_api_orders": ([], list[CryptoApiOrder]),
    "get_crypto_api_order_info": ([positional("order_id", str)], CryptoApiOrder),
    "cancel_crypto_api_order": ([positional("order_id", str)], CryptoApiOrder | None),
    "cancel_all_crypto_api_orders": ([], list[CryptoApiOrder]),
}
METHODS = {**PLACEMENTS, **CALLS}
MODELS = (CryptoApiOrder, CryptoApiOrderConfig, CryptoApiOrderExecution)
# Each post-send subclass and the kind it also is.
SENT_SUBCLASSES: dict[type[CryptoApiOrderSentError], type[Exception]] = {
    CryptoApiOrderRefusedError: RequestRefusedError,
    CryptoApiOrderRetryLaterError: RetryLaterError,
    CryptoApiOrderKeysRefusedError: CryptoApiKeysRefusedError,
    CryptoApiOrderTimeoutError: RequestTimeoutError,
    CryptoApiOrderConnectionFailedError: ConnectionFailedError,
    CryptoApiOrderUnexpectedResponseError: UnexpectedResponseError,
}
EXCEPTIONS = (CryptoApiOrderSentError, *SENT_SUBCLASSES)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


def parameters(method: object) -> list[tuple[str, inspect._ParameterKind, object, object]]:
    signature = inspect.signature(method, eval_str=True)  # pyright: ignore[reportArgumentType]
    return [(p.name, p.kind, p.default, p.annotation) for p in signature.parameters.values()]


# The signatures, on both clients


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_its_documented_signature(cls: type[Client] | type[AsyncClient], name: str):
    expected, returns = METHODS[name]
    method = getattr(cls, name)

    assert parameters(method) == [("self", POSITIONAL, EMPTY, EMPTY), *expected]
    assert inspect.signature(method, eval_str=True).return_annotation == returns


@pytest.mark.parametrize("name", METHODS)
def test_each_async_method_is_a_coroutine_with_the_same_parameters(name: str):
    sync, coroutine = getattr(Client, name), getattr(AsyncClient, name)

    assert not inspect.iscoroutinefunction(sync)
    assert inspect.iscoroutinefunction(coroutine)
    assert parameters(coroutine) == parameters(sync)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_method_follows_the_convention(cls: type[Client] | type[AsyncClient], name: str):
    assert_follows_convention(getattr(cls, name))


def test_a_client_never_logged_in_places_with_keys(logged_out_client: Client, http: HttpMock):
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, json=order(client_order_id=None))

    placed = keyed(logged_out_client).order_crypto_api_limit(SYMBOL, "100", "buy", "0.123400")

    assert isinstance(placed, CryptoApiOrder)


# Each call: the method, its order request's path after the orders path, the answer, and how
# many requests it sends.
LOGGED_OUT_CALLS = [
    pytest.param(("get_all_crypto_api_orders", "", page([]), 2), id="list"),
    pytest.param(
        ("cancel_crypto_api_order", "synthetic-order-1/cancel/", "synthetic", 3), id="cancel"
    ),
]


@pytest.mark.parametrize("case", LOGGED_OUT_CALLS)
def test_a_client_never_logged_in_reads_and_cancels_with_keys(
    logged_out_client: Client, http: HttpMock, case: tuple[str, str, object, int]
):
    method, path, answer, sent = case
    serve_account(http)
    http.get(f"{ORDERS_URL}synthetic-order-1/", json=order(id="synthetic-order-1"))
    http.add("GET" if not path else "POST", ORDERS_URL + path, json=answer)
    arguments = ("synthetic-order-1",) if path else ()

    getattr(keyed(logged_out_client), method)(*arguments)

    assert len(http.calls) == sent


def test_the_slot_composes_the_order_mixins():
    jobs = (order_placement, order_reads, order_cancels)
    for composed, mixins in (
        (_crypto_trading_api.SyncMethods, [job.SyncMethods for job in jobs]),
        (_crypto_trading_api.AsyncMethods, [job.AsyncMethods for job in jobs]),
    ):
        for name in METHODS:
            (mixin,) = [mixin for mixin in mixins if name in vars(mixin)]
            assert issubclass(composed, mixin)
            assert getattr(composed, name) is vars(mixin)[name]


# The models and exceptions, exported


@pytest.mark.parametrize("cls", [*MODELS, *EXCEPTIONS], ids=lambda c: c.__name__)
def test_each_class_is_exported_from_the_package_through_the_slot(cls: type[object]):
    name = cls.__name__

    assert name in greenrobin_stocks.__all__
    assert name in _crypto_trading_api.__all__
    assert getattr(greenrobin_stocks, name) is cls


@pytest.mark.parametrize("model", MODELS, ids=lambda m: m.__name__)
def test_each_model_is_on_the_model_base(model: type[object]):
    assert issubclass(model, Model)


@pytest.mark.parametrize("error", EXCEPTIONS, ids=lambda e: e.__name__)
def test_each_exception_is_on_the_library_base(error: type[Exception]):
    assert issubclass(error, GreenrobinStocksError)


@pytest.mark.parametrize(("subclass", "kind"), SENT_SUBCLASSES.items(), ids=lambda c: c.__name__)
def test_each_post_send_exception_is_its_kind_and_the_sent_error(
    subclass: type[CryptoApiOrderSentError], kind: type[Exception]
):
    assert issubclass(subclass, kind)
    assert issubclass(subclass, CryptoApiOrderSentError)
    assert CryptoApiOrderSentError.__annotations__ == {"client_order_id": str}


@pytest.mark.parametrize(
    "module",
    [
        "order_models",
        "order_errors",
        "order_vocabulary",
        "order_echo",
        "order_placement",
        "order_reads",
        "order_cancels",
    ],
)
def test_no_module_level_name_of_the_orders_is_a_removed_name(module: str):
    full = f"{_crypto_trading_api.__name__}.{module}"
    namespace = vars(importlib.import_module(full))
    defined = {
        name
        for name, value in namespace.items()
        if (defined_in(value) if isinstance(value, type) else getattr(value, "__module__", full))
        == full
        and not name.startswith("__")
    }

    assert defined
    assert defined.isdisjoint(REMOVED_NAMES)
    names = {*METHODS, *(c.__name__ for c in (*MODELS, *EXCEPTIONS))}
    assert names.isdisjoint(REMOVED_NAMES)


# What each docstring warns and documents

# A placement's may-have-been-placed warning: where to look before placing the order again.
MAY_HAVE_BEEN_PLACED = (
    "after a failure, look for the exception's ``client_order_id`` in "
    "``get_all_crypto_api_orders(symbol=...)``, with the pair's symbol, before placing the "
    "order again."
)
# Each cancel's warnings that a cancel may have been accepted, by where each stands: anywhere in
# the docstring, or in one Raises entry.
MAY_HAVE_BEEN_ACCEPTED = {
    "cancel_crypto_api_order": {
        "docstring": ["the cancel may have reached Robinhood."],
        "UnexpectedResponseError": ["; the cancel may have been accepted."],
    },
    "cancel_all_crypto_api_orders": {
        "docstring": [
            "A cancel whose answer makes ``cancel_crypto_api_order`` raise "
            "``UnexpectedResponseError`` counts as failed, though Robinhood may have cancelled "
            "the order.",
            "Any other exception that isn't a ``RequestFailedError`` stops it the same way, and "
            "the cancel it stopped may have been accepted.",
        ],
    },
}


def doc_of(cls: type[Client] | type[AsyncClient], name: str) -> str:
    """The method's docstring with its line breaks and indents folded into single spaces."""
    return " ".join((inspect.getdoc(getattr(cls, name)) or "").split())


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", PLACEMENTS)
def test_each_placement_docstring_warns_against_placing_the_order_twice(
    cls: type[Client] | type[AsyncClient], name: str
):
    assert MAY_HAVE_BEEN_PLACED in doc_of(cls, name)


# Each placement's CryptoApiOrderSentError entry whole, on one line as ``entries`` gives it: the
# warning, the action, and the link to the Error handling page's section that holds the rules.
SENT_ERROR_ENTRY = (
    "The order's POST was sent or tried, then failed; the exception is also the failure's kind "
    "and carries the ``client_order_id`` sent. The order may have been placed: look for "
    "``client_order_id`` in ``get_all_crypto_api_orders(symbol=...)`` before placing it again. "
    "The Error handling page gives the full rules: "
    "https://jartan-llc.github.io/greenrobin-stocks/error-handling.html#cryptoapiordersenterror"
)
ERROR_GUIDE = Path(__file__).parents[1] / "examples" / "pages" / "error-handling.md"


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", PLACEMENTS)
def test_each_placements_sent_error_entry_is_the_short_warning_and_its_link(
    cls: type[Client] | type[AsyncClient], name: str
):
    assert entries(getattr(cls, name))["CryptoApiOrderSentError"] == SENT_ERROR_ENTRY


def test_the_sent_error_link_is_the_anchor_of_the_error_guides_heading():
    page = ERROR_GUIDE.read_text(encoding="utf-8")
    heading = re.search(r"^### (CryptoApiOrderSentError)$", page, re.MULTILINE)

    assert heading is not None
    assert SENT_ERROR_ENTRY.endswith(f"/error-handling.html#{heading.group(1).lower()}")


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", MAY_HAVE_BEEN_ACCEPTED)
def test_each_cancel_warns_a_cancel_may_have_been_accepted(
    cls: type[Client] | type[AsyncClient], name: str
):
    for where, warnings in MAY_HAVE_BEEN_ACCEPTED[name].items():
        text = text_at(getattr(cls, name), where)
        for warning in warnings:
            assert warning in text, warning


# Each Raises entry refused before the order or cancel is sent, with the sentences saying so, in
# the entry's order.
NOTHING_SENT = "; nothing is sent."
NO_ORDER_SENT = "; no order is sent."
NO_CANCEL_SENT = "; no cancel is sent."
PLACEMENT_REFUSED_BEFORE_SENDING = {
    "TypeError": (NOTHING_SENT,),
    "ValueError": (
        ", and nothing is sent; or",  # an argument refused before any request
        ", and only the pair was read.",  # a number off the pair's increment
    ),
    "UnknownCryptoPairError": (NO_ORDER_SENT,),
    "UnreadableFieldError": (NO_ORDER_SENT,),
    "UnusableCryptoDataError": (NO_ORDER_SENT,),
    "CryptoApiKeysMissingError": (NOTHING_SENT,),
    "RequestFailedError": ("The pair read failed; no order is sent.",),
}
REFUSED_BEFORE_SENDING: dict[str, dict[str, tuple[str, ...]]] = {
    **dict.fromkeys(PLACEMENTS, PLACEMENT_REFUSED_BEFORE_SENDING),
    "cancel_crypto_api_order": {
        "TypeError": (NOTHING_SENT,),
        "ValueError": (NOTHING_SENT,),
        "CryptoApiKeysMissingError": (NOTHING_SENT,),
        "CryptoApiKeysRefusedError": (", and no cancel is sent,",),
        "IncompleteResponseError": (NO_CANCEL_SENT,),
        "RequestRefusedError": (", and no cancel is sent;", "may have been accepted"),
        "UnexpectedResponseError": (", and no cancel is sent;", "may have been accepted"),
        "RequestTimeoutError": (", and no cancel is sent;", "may have been accepted"),
        "ConnectionFailedError": (", and no cancel is sent;", "may have been accepted"),
    },
    "cancel_all_crypto_api_orders": {
        "UnexpectedResponseError": (NO_CANCEL_SENT,),
        "IncompleteResponseError": (NO_CANCEL_SENT,),
        "CryptoApiKeysMissingError": (NOTHING_SENT,),
        "CryptoApiKeysRefusedError": ("on the read, and no cancel is sent,",),
        "RequestRefusedError": (NO_CANCEL_SENT,),
        "RequestTimeoutError": (NO_CANCEL_SENT,),
        "ConnectionFailedError": (NO_CANCEL_SENT,),
    },
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", REFUSED_BEFORE_SENDING)
def test_each_raises_entry_says_what_was_sent(cls: type[Client] | type[AsyncClient], name: str):
    found = entries(getattr(cls, name))

    for error, sentences in REFUSED_BEFORE_SENDING[name].items():
        assert re.search(".*".join(map(re.escape, sentences)), found[error]), error


# The exceptions each order read and cancel names in its Raises, exactly.
READ_ERRORS = {
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    IncompleteResponseError,
    RequestRefusedError,
    UnexpectedResponseError,
    RequestTimeoutError,
    ConnectionFailedError,
}
RAISED: dict[str, set[type[BaseException]]] = {
    "get_all_crypto_api_orders": {TypeError, ValueError, UnreadableFieldError, *READ_ERRORS},
    "get_all_open_crypto_api_orders": {UnreadableFieldError, *READ_ERRORS},
    "get_crypto_api_order_info": {TypeError, ValueError, UnreadableFieldError, *READ_ERRORS},
    "cancel_crypto_api_order": {TypeError, ValueError, *READ_ERRORS},
    "cancel_all_crypto_api_orders": {CancelAllError, *READ_ERRORS},
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", RAISED)
def test_each_order_read_and_cancel_names_exactly_its_exceptions(
    cls: type[Client] | type[AsyncClient], name: str
):
    assert raised(getattr(cls, name)) == RAISED[name]


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_list_docstring_documents_each_filter(cls: type[Client] | type[AsyncClient]):
    doc = doc_of(cls, "get_all_crypto_api_orders")
    args = doc.split(" Args: ", maxsplit=1)[1].split(" Returns: ", maxsplit=1)[0]

    for name in FILTERS:
        assert f"{name}: " in args, name


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_has_a_raises_section(cls: type[Client] | type[AsyncClient], name: str):
    assert "\nRaises:\n" in (inspect.getdoc(getattr(cls, name)) or "")
