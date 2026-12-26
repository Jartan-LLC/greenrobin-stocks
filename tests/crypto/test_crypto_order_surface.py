"""The crypto order methods' public surface: names, signatures, docs, exports.

The whole-surface test (``tests/client/test_surface.py``) also checks every method and
exported class here against the convention, and the two clients' parity.
"""

import inspect
import pickle
import re
from collections.abc import Callable
from typing import Any
from unittest import mock

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    CryptoOrder,
    CryptoOrderExecution,
    GreenrobinStocksError,
    LoginRequiredError,
    MultipleProductAccountsError,
    NoCryptoAccountError,
    RequestFailedError,
    UnexpectedResponseError,
    UnknownCryptoPairError,
    UnreadableFieldError,
    UnusableCryptoDataError,
    _crypto,
)
from greenrobin_stocks._core import ClientState
from greenrobin_stocks._crypto.order_errors import (
    ABSENT_OR_NOT_POSITIVE,
    NO_ID,
    ROUNDS_TO_ZERO,
    TOO_LONG_TO_WRITE,
)
from greenrobin_stocks._models.base import declared_fields
from tests.conftest import HttpMock
from tests.crypto.support import DOGE_PAIR_ID, LIVE_READ_ORDER_FIELDS, on_client, placed_note
from tests.docstring_raises import entries, raised

pytestmark = pytest.mark.unit

EMPTY = inspect.Parameter.empty
KEYWORD = inspect.Parameter.KEYWORD_ONLY
POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
# Each method's parameters after self: name, kind and default.
SIGNATURES: dict[str, list[tuple[str, Any, Any]]] = {
    **{
        f"order_{side}_crypto_by_quantity": [
            ("symbol", POSITIONAL, EMPTY),
            ("quantity", POSITIONAL, EMPTY),
            ("time_in_force", KEYWORD, "gtc"),
            ("ref_id", KEYWORD, None),
        ]
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_by_price": [
            ("symbol", POSITIONAL, EMPTY),
            ("amount_in_dollars", POSITIONAL, EMPTY),
            ("time_in_force", KEYWORD, "gtc"),
            ("ref_id", KEYWORD, None),
        ]
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_limit": [
            ("symbol", POSITIONAL, EMPTY),
            ("quantity", POSITIONAL, EMPTY),
            ("limit_price", POSITIONAL, EMPTY),
            ("time_in_force", KEYWORD, "gtc"),
            ("ref_id", KEYWORD, None),
        ]
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_limit_by_price": [
            ("symbol", POSITIONAL, EMPTY),
            ("amount_in_dollars", POSITIONAL, EMPTY),
            ("limit_price", POSITIONAL, EMPTY),
            ("time_in_force", KEYWORD, "gtc"),
            ("ref_id", KEYWORD, None),
        ]
        for side in ("buy", "sell")
    },
    "order_crypto": [
        ("symbol", POSITIONAL, EMPTY),
        ("quantity_or_price", POSITIONAL, EMPTY),
        ("side", POSITIONAL, EMPTY),
        ("amount_in", KEYWORD, "quantity"),
        ("limit_price", KEYWORD, None),
        ("time_in_force", KEYWORD, "gtc"),
        ("ref_id", KEYWORD, None),
    ],
}
METHODS = tuple(SIGNATURES)
EXPORTS = (
    "CryptoOrder",
    "CryptoOrderExecution",
    "NoCryptoAccountError",
    "UnusableCryptoDataError",
)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]


def doc_of(cls: type, name: str) -> str:
    """The method's docstring with its line breaks and indents collapsed to single spaces."""
    return " ".join((inspect.getdoc(getattr(cls, name)) or "").split())


# The order methods on both clients, coroutines on the async one


@pytest.mark.parametrize("name", METHODS)
def test_each_order_method_is_on_both_clients(name: str):
    assert callable(getattr(Client, name))
    assert not inspect.iscoroutinefunction(getattr(Client, name))
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_order_method_has_its_signature(cls: type, name: str):
    signature = inspect.signature(getattr(cls, name))
    parameters = list(signature.parameters.values())[1:]

    assert [(p.name, p.kind, p.default) for p in parameters] == SIGNATURES[name]
    assert {p.name for p in parameters}.isdisjoint({"account_number", "jsonify", "info"})
    assert signature.return_annotation is CryptoOrder


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_numeric_parameters_take_decimal_str_or_int(cls: type[Client] | type[AsyncClient]):
    hints = inspect.get_annotations(cls.order_crypto, eval_str=True)

    assert str(hints["quantity_or_price"]) == "decimal.Decimal | str | int"
    assert str(hints["limit_price"]) == "decimal.Decimal | str | int | None"
    assert hints["side"] is str


# What each docstring says

# The may-have-been-placed warning, by where each part stands: where to look before placing
# again, in the paragraphs, and which failures carry the note, in the RequestFailedError entry.
MAY_HAVE_BEEN_PLACED = {
    "docstring": (
        "read the open orders (``get_all_open_crypto_orders``) and the recent order history "
        "(``get_all_crypto_orders``) before placing it again, because an order that filled "
        "meanwhile is no longer open."
    ),
    "RequestFailedError": (
        "A failure of the POST after it was sent, such as a 5xx, a read or write timeout or "
        f'a dropped connection, carries the note "{placed_note("<ref_id>")}" in ``__notes__``, '
        "and its ``ref_id`` holds the ``ref_id`` sent; a 4xx refusal other than a 408 or 409 and "
        "a POST never sent, such as a refused connection, carry neither."
    ),
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_warns_against_placing_the_order_twice(cls: type, name: str):
    doc = doc_of(cls, name)

    assert MAY_HAVE_BEEN_PLACED["docstring"] in doc
    returns = doc.split(" Returns: ", maxsplit=1)[1].split(" Raises: ", maxsplit=1)[0]
    assert "None" not in returns


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_names_every_error_it_raises(cls: type, name: str):
    assert {
        LoginRequiredError,
        TypeError,
        ValueError,
        NoCryptoAccountError,
        MultipleProductAccountsError,
        UnknownCryptoPairError,
        UnusableCryptoDataError,
        RequestFailedError,
        UnexpectedResponseError,
        UnreadableFieldError,
    } == raised(getattr(cls, name))


NOTHING_SENT = "; nothing is sent."
NO_ORDER_SENT = "; no order is sent."
NO_QUOTE_OR_ORDER_SENT = "; no quote or order is sent."
# The ValueError entry's endings after its first, each for a number refused after the reads.
REFUSED_AFTER_READS: dict[str, tuple[str, ...]] = {
    **{
        f"order_{side}_crypto_by_quantity": (
            NO_QUOTE_OR_ORDER_SENT,  # a quantity off the increment
        )
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_by_price": (
            NO_ORDER_SENT,  # an amount whose quantity is too long to send
        )
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_limit": (
            NO_ORDER_SENT,  # a price or quantity off the increment
        )
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_limit_by_price": (
            NO_ORDER_SENT,  # a limit price off the increment
            NO_ORDER_SENT,  # an amount whose quantity is too long to send
        )
        for side in ("buy", "sell")
    },
    "order_crypto": (
        NO_QUOTE_OR_ORDER_SENT,  # a price or quantity off the increment
        NO_ORDER_SENT,  # a dollar amount whose quantity is too long to send
    ),
}
# Each Raises entry refused before the order is sent, with the sentences saying so, in the
# entry's order.
REFUSED_BEFORE_SENDING: dict[str, dict[str, tuple[str, ...]]] = {
    name: {
        "LoginRequiredError": (NOTHING_SENT,),
        "TypeError": (NOTHING_SENT,),
        "ValueError": (
            NOTHING_SENT,  # an argument refused before any request
            *REFUSED_AFTER_READS[name],
        ),
        "NoCryptoAccountError": ("; nothing else is sent.",),
        "MultipleProductAccountsError": ("; nothing else is sent.",),
        "UnknownCryptoPairError": (NO_ORDER_SENT,),
        "UnusableCryptoDataError": (NO_ORDER_SENT,),
        "UnexpectedResponseError": (NO_ORDER_SENT,),
        "UnreadableFieldError": (NO_ORDER_SENT,),
    }
    for name in METHODS
}


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_raises_entry_says_what_was_sent(cls: type, name: str):
    found = entries(getattr(cls, name))

    for error, sentences in REFUSED_BEFORE_SENDING[name].items():
        assert re.search(".*".join(map(re.escape, sentences)), found[error]), error


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_unexpected_answer_entry_says_which_side_of_the_post_it_is_on(cls: type, name: str):
    entry = entries(getattr(cls, name))["UnexpectedResponseError"]
    before, sent, after = entry.partition(NO_ORDER_SENT)

    assert sent
    assert "A page isn't a page of results" in before
    assert "links off Robinhood's hosts" in before
    assert "After the POST" in after
    assert "the order may have been placed" in after
    assert "the order may have been placed" not in before


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_which_post_failures_say_the_order_may_have_been_placed(
    cls: type, name: str
):
    entry = entries(getattr(cls, name))["RequestFailedError"]

    assert MAY_HAVE_BEEN_PLACED["RequestFailedError"] in entry


# The exports


def test_the_slot_exports_the_order_models_and_the_two_exceptions():
    for name in EXPORTS:
        assert name in _crypto.__all__
        assert name in greenrobin_stocks.__all__
        value = getattr(greenrobin_stocks, name)
        assert isinstance(value, type)
        assert value is getattr(_crypto, name)
        assert inspect.getdoc(value)


def documented_fields(model: type) -> list[str]:
    """The field names of ``model``'s ``Attributes:`` section, in order."""
    attributes = (inspect.getdoc(model) or "").split("Attributes:\n", maxsplit=1)[1]
    return [
        line.split(":")[0].strip()
        for line in attributes.splitlines()
        if line.startswith("    ") and not line.startswith("        ")
    ]


def test_the_order_model_documents_its_fields():
    doc = inspect.getdoc(CryptoOrder) or ""
    fields = (
        *("id", "ref_id", "account_id", "currency_pair_id", "side", "type", "state"),
        *("time_in_force", "price", "quantity", "cumulative_quantity"),
        *("created_at", "updated_at"),
        *("cancel_url", "average_price", "last_transaction_at"),
        *LIVE_READ_ORDER_FIELDS,
    )

    assert set(fields) <= set(declared_fields(CryptoOrder))
    assert [name for name in declared_fields(CryptoOrder) if name in fields] == list(fields)
    assert documented_fields(CryptoOrder) == list(declared_fields(CryptoOrder))
    assert "raw" not in doc.split("Attributes:\n", maxsplit=1)[1]


def test_the_execution_model_declares_and_documents_its_fields():
    fields = ("effective_price", "fee_ratio", "id", "notional", "quantity", "timestamp")

    declared = declared_fields(CryptoOrderExecution)

    assert set(fields) <= set(declared)
    assert [name for name in declared if name in fields] == list(fields)
    assert documented_fields(CryptoOrderExecution) == list(declared)


# The exceptions: attributes, messages, args, bases


def test_no_crypto_account_takes_nothing_and_has_its_message():
    error = NoCryptoAccountError()

    assert error.args == (
        "this login has no crypto account: open one in Robinhood before trading crypto",
    )
    assert NoCryptoAccountError.__bases__ == (GreenrobinStocksError,)
    assert not isinstance(error, ValueError | RequestFailedError)
    doc = " ".join((inspect.getdoc(NoCryptoAccountError) or "").split())
    assert "after the crypto account read" in doc
    assert "nothing else is sent" in doc


@pytest.mark.parametrize(
    ("crypto_id", "message"),
    [
        (
            DOGE_PAIR_ID,
            "cannot place a crypto order for ' doge ': CryptoCurrencyPair.min_order_price_increment "
            f"is absent, zero or negative (pair {DOGE_PAIR_ID})",
        ),
        (
            None,
            "cannot place a crypto order for ' doge ': CryptoCurrencyPair.min_order_price_increment "
            "is absent, zero or negative",
        ),
    ],
    ids=["with-pair", "without-pair"],
)
def test_the_data_error_carries_its_four_attributes(crypto_id: str | None, message: str):
    error = UnusableCryptoDataError(
        symbol=" doge ",
        crypto_id=crypto_id,
        field="CryptoCurrencyPair.min_order_price_increment",
        reason="is absent, zero or negative",
    )

    assert (error.symbol, error.crypto_id, error.field, error.reason) == (
        " doge ",
        crypto_id,
        "CryptoCurrencyPair.min_order_price_increment",
        "is absent, zero or negative",
    )
    assert error.args == (message,)
    assert UnusableCryptoDataError.__bases__ == (GreenrobinStocksError,)
    assert not isinstance(error, ValueError | RequestFailedError)


@pytest.mark.parametrize(
    "reason", [NO_ID, ABSENT_OR_NOT_POSITIVE, ROUNDS_TO_ZERO, TOO_LONG_TO_WRITE]
)
def test_the_data_error_documents_each_reason_it_gives(reason: str):
    # The constants are private, so the docstring is where a caller learns the values.
    doc = " ".join((inspect.getdoc(UnusableCryptoDataError) or "").split())

    assert f'``"{reason}"``' in doc


def test_the_data_error_comes_back_whole_through_pickle():
    error = UnusableCryptoDataError(
        symbol="DOGE",
        crypto_id=DOGE_PAIR_ID,
        field="CryptoCurrencyPair.min_order_price_increment",
        reason=TOO_LONG_TO_WRITE,
    )

    rebuilt = pickle.loads(pickle.dumps(error))  # noqa: S301 -- loads only what it dumped

    assert type(rebuilt) is UnusableCryptoDataError
    assert (rebuilt.args, vars(rebuilt)) == (error.args, vars(error))


def test_the_data_error_takes_keywords_only():
    parameters = list(inspect.signature(UnusableCryptoDataError).parameters.values())

    assert [(p.name, p.kind) for p in parameters] == [
        (name, KEYWORD) for name in ("symbol", "crypto_id", "field", "reason")
    ]


# The guard on each method, before any request

GUARDED: list[Any] = [
    pytest.param(
        on_client(lambda c: c.order_buy_crypto_by_quantity("DOGE", "10")),
        id="order_buy_crypto_by_quantity",
    ),
    pytest.param(
        on_client(lambda c: c.order_sell_crypto_by_quantity("DOGE", "10")),
        id="order_sell_crypto_by_quantity",
    ),
    pytest.param(
        on_client(lambda c: c.order_buy_crypto_by_price("DOGE", "1")),
        id="order_buy_crypto_by_price",
    ),
    pytest.param(
        on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")),
        id="order_sell_crypto_by_price",
    ),
    pytest.param(
        on_client(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.01")),
        id="order_buy_crypto_limit",
    ),
    pytest.param(
        on_client(lambda c: c.order_sell_crypto_limit("DOGE", "10", "0.01")),
        id="order_sell_crypto_limit",
    ),
    pytest.param(
        on_client(lambda c: c.order_buy_crypto_limit_by_price("DOGE", "1", "0.05")),
        id="order_buy_crypto_limit_by_price",
    ),
    pytest.param(
        on_client(lambda c: c.order_sell_crypto_limit_by_price("DOGE", "1", "0.05")),
        id="order_sell_crypto_limit_by_price",
    ),
    pytest.param(on_client(lambda c: c.order_crypto("DOGE", "10", "buy")), id="order_crypto"),
]


def test_the_guard_covers_every_order_method():
    assert sorted(param.id for param in GUARDED) == sorted(METHODS)


@pytest.mark.parametrize("call", GUARDED)
def test_each_order_method_needs_a_logged_in_client(
    logged_out_client: Client, http: HttpMock, call: Callable[[Client], object]
):
    with pytest.raises(
        LoginRequiredError, match=r"needs a logged-in client: call login\(\) first$"
    ):
        call(logged_out_client)

    assert http.calls == []


# The slot keeps no state and adds no client doc


def test_the_slot_adds_no_client_doc_and_sets_up_no_state():
    state = mock.create_autospec(ClientState, instance=True)

    _crypto.construct(state)

    assert state.mock_calls == []
    assert _crypto.CLIENT_DOC == ""
