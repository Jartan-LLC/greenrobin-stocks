"""The crypto order methods' public surface: names, signatures, docs, exports.

The whole-surface test (``tests/client/test_surface.py``) also checks every method and
exported class here against the convention, and the two clients' parity.
"""

import inspect
import pickle
from collections.abc import Callable
from typing import Any
from unittest import mock

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    CryptoOrder,
    GreenrobinStocksError,
    LoginRequiredError,
    NoCryptoAccountError,
    RequestFailedError,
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
from tests.conftest import HttpMock
from tests.crypto.support import DOGE_PAIR_ID, PLACED_NOTE, on_client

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
        ]
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_by_price": [
            ("symbol", POSITIONAL, EMPTY),
            ("amount_in_dollars", POSITIONAL, EMPTY),
            ("time_in_force", KEYWORD, "gtc"),
        ]
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_limit": [
            ("symbol", POSITIONAL, EMPTY),
            ("quantity", POSITIONAL, EMPTY),
            ("limit_price", POSITIONAL, EMPTY),
            ("time_in_force", KEYWORD, "gtc"),
        ]
        for side in ("buy", "sell")
    },
    **{
        f"order_{side}_crypto_limit_by_price": [
            ("symbol", POSITIONAL, EMPTY),
            ("amount_in_dollars", POSITIONAL, EMPTY),
            ("limit_price", POSITIONAL, EMPTY),
            ("time_in_force", KEYWORD, "gtc"),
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
    ],
}
METHODS = tuple(SIGNATURES)
MARKET = (
    "order_buy_crypto_by_quantity",
    "order_sell_crypto_by_quantity",
    "order_buy_crypto_by_price",
    "order_sell_crypto_by_price",
)
BY_DOLLAR = {
    "order_buy_crypto_by_price": "the ask as read",
    "order_sell_crypto_by_price": "the price sent",
    "order_buy_crypto_limit_by_price": "the limit price",
    "order_sell_crypto_limit_by_price": "the limit price",
}
# A market by-dollar order sends a computed price and quantity only: no caller value to refuse.
MARKET_BY_DOLLAR = ("order_buy_crypto_by_price", "order_sell_crypto_by_price")
LIMIT = tuple(name for name in METHODS if "_limit" in name)
EXPORTS = ("CryptoOrder", "NoCryptoAccountError", "UnusableCryptoDataError")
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
    assert "CryptoOrder | None" in str(signature.return_annotation)


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_numeric_parameters_take_decimal_str_or_int(cls: type[Client] | type[AsyncClient]):
    hints = inspect.get_annotations(cls.order_crypto, eval_str=True)

    assert str(hints["quantity_or_price"]) == "decimal.Decimal | str | int"
    assert str(hints["limit_price"]) == "decimal.Decimal | str | int | None"
    assert hints["side"] is str


# What each docstring says


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_the_no_account_and_send_once_rules(cls: type, name: str):
    doc = doc_of(cls, name)

    assert (
        "With no crypto account it raises ``NoCryptoAccountError`` after the account read "
        "and sends nothing else." in doc
    )
    assert (
        "The order's POST is never resent after a timeout, a lost connection or any answer "
        "but a 401, which gets one resend, with the same ``ref_id``, once the session is "
        "renewed." in doc
    )
    assert (
        "read the open orders (``get_all_open_crypto_orders``) and the recent order history "
        "(``get_all_crypto_orders``) before placing it again, because an order that filled "
        "meanwhile is no longer open." in doc
    )
    returns = doc.split(" Returns: ", maxsplit=1)[1].split(" Raises: ", maxsplit=1)[0]
    assert "``None`` when Robinhood accepted the order" in returns
    assert "the order is placed" in returns
    assert "Don't place it again." in returns
    raises = doc.split(" Raises: ", maxsplit=1)[1]
    for error in (
        "LoginRequiredError",
        "TypeError",
        "ValueError",
        "NoCryptoAccountError",
        "UnknownCryptoPairError",
        "UnusableCryptoDataError",
        "RequestFailedError",
        "UnreadableFieldError",
    ):
        assert f"{error}: " in raises


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_which_post_failures_say_the_order_may_have_been_placed(
    cls: type, name: str
):
    raises = doc_of(cls, name).split(" Raises: ", maxsplit=1)[1]

    assert (
        "A failure of the POST after it was sent, such as a 5xx, a read or write timeout or "
        f'a dropped connection, carries the note "{PLACED_NOTE}" in ``__notes__``; a 4xx '
        "refusal and a POST never sent, such as a refused connection, carry none." in raises
    )


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_a_docstring_states_the_increment_rule_only_where_the_caller_gives_a_value(
    cls: type, name: str
):
    doc = doc_of(cls, name)
    gives_a_value = name not in MARKET_BY_DOLLAR

    assert ("is refused with ``ValueError``, never rounded." in doc) == gives_a_value
    assert ("off the pair's increment" in doc.split(" Raises: ", maxsplit=1)[1]) == gives_a_value


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_only_a_by_dollar_docstring_refuses_an_amount_too_large_after_the_reads(
    cls: type, name: str
):
    value_error = (
        doc_of(cls, name)
        .split(" ValueError: ", maxsplit=1)[1]
        .split(" NoCryptoAccountError: ", maxsplit=1)[0]
    )
    by_dollar = name in BY_DOLLAR or name == "order_crypto"

    assert ("too large for the" in value_error) == by_dollar
    assert ("whose quantity is too long to send, raises it after" in value_error) == by_dollar


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_a_docstring_gives_a_pair_increment_too_long_to_write_to_the_data_error(
    cls: type, name: str
):
    raises = doc_of(cls, name).split(" Raises: ", maxsplit=1)[1]
    value_error = raises.split(" ValueError: ", maxsplit=1)[1].split(" NoCryptoAccountError: ")[0]
    data_error = raises.split(" UnusableCryptoDataError: ", maxsplit=1)[1]

    # A limit order reads no quote, so only the others name the quote among the data.
    named = "account or pair" if name in LIMIT else "account, pair or quote"

    assert "decimal places" not in value_error
    assert "increment with too many" not in value_error
    assert data_error.startswith(f"Robinhood's {named} data can't place the order")
    assert name not in LIMIT or "no quote" not in raises


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_a_docstring_refuses_an_empty_symbol_and_any_time_in_force_but_gtc(cls: type, name: str):
    value_error = doc_of(cls, name).split(" ValueError: ", maxsplit=1)[1]

    assert "``symbol`` is empty once trimmed" in value_error
    assert '``time_in_force`` is anything but ``"gtc"``' in value_error


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_only_a_limit_docstring_refuses_a_none_limit_price(cls: type, name: str):
    raises = doc_of(cls, name).split(" Raises: ", maxsplit=1)[1]

    assert ("a required limit price is ``None``" in raises) == (name in LIMIT)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_states_gtc_as_the_default_and_only_value(cls: type, name: str):
    doc = doc_of(cls, name)
    args = doc.split(" Args: ", maxsplit=1)[1].split(" Returns: ", maxsplit=1)[0]
    time_in_force = args.split(" time_in_force: ", maxsplit=1)[1]

    assert time_in_force.startswith(
        'The time in force, ``"gtc"`` (good till cancelled) by default and the only value crypto'
        ' orders accept, in any case, surrounding spaces ignored; it is sent as ``"gtc"``.'
    )


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", [*MARKET, "order_crypto"])
def test_a_market_docstring_states_the_rounding_direction_and_why(cls: type, name: str):
    doc = doc_of(cls, name)

    if "_buy_" in name or name == "order_crypto":
        assert "the ask rounded up to the pair's price increment" in doc
    if "_sell_" in name or name == "order_crypto":
        assert "the bid rounded down to the pair's price increment" in doc
    assert "so the price sent never makes the order stricter than the quote" in doc


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", [*BY_DOLLAR, "order_crypto"])
def test_a_by_dollar_docstring_states_the_bound_reference_and_any_over_held_sell(
    cls: type, name: str
):
    doc = doc_of(cls, name)
    sells = "_sell_" in name or name == "order_crypto"

    assert (
        "never under the amount, and over it by less than one quantity step at the "
        "reference price" in doc
    )
    references = BY_DOLLAR.values() if name == "order_crypto" else [BY_DOLLAR[name]]
    for reference in references:
        assert reference in doc.split("which is ", maxsplit=1)[1]
    assert ("that is left to Robinhood's answer" in doc) == sells
    assert ("``order_sell_crypto_by_quantity``" in doc) == sells


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_the_two_clients_document_each_method_alike(cls: type, name: str):
    assert inspect.getdoc(getattr(cls, name)) == inspect.getdoc(getattr(Client, name))


# The exports


def test_the_slot_exports_the_order_model_and_the_two_exceptions():
    for name in EXPORTS:
        assert name in _crypto.__all__
        assert name in greenrobin_stocks.__all__
        value = getattr(greenrobin_stocks, name)
        assert isinstance(value, type)
        assert value is getattr(_crypto, name)
        assert inspect.getdoc(value)


def test_the_order_model_documents_its_fields():
    doc = inspect.getdoc(CryptoOrder) or ""
    fields = (
        *("id", "ref_id", "account_id", "currency_pair_id", "side", "type", "state"),
        *("time_in_force", "price", "quantity", "cumulative_quantity"),
        *("created_at", "updated_at"),
        *("cancel_url", "average_price", "fees", "last_transaction_at"),
    )

    attributes = doc.split("Attributes:\n", maxsplit=1)[1]
    assert [
        line.split(":")[0].strip()
        for line in attributes.splitlines()
        if line.startswith("    ") and not line.startswith("        ")
    ] == list(fields)
    assert "raw" not in attributes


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
    ("pair_id", "message"),
    [
        (
            DOGE_PAIR_ID,
            "cannot place a crypto order for ' doge ': CurrencyPair.min_order_price_increment "
            f"is absent, zero or negative (pair {DOGE_PAIR_ID})",
        ),
        (
            None,
            "cannot place a crypto order for ' doge ': CurrencyPair.min_order_price_increment "
            "is absent, zero or negative",
        ),
    ],
    ids=["with-pair", "without-pair"],
)
def test_the_data_error_carries_its_four_attributes(pair_id: str | None, message: str):
    error = UnusableCryptoDataError(
        symbol=" doge ",
        pair_id=pair_id,
        field="CurrencyPair.min_order_price_increment",
        reason="is absent, zero or negative",
    )

    assert (error.symbol, error.pair_id, error.field, error.reason) == (
        " doge ",
        pair_id,
        "CurrencyPair.min_order_price_increment",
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
        pair_id=DOGE_PAIR_ID,
        field="CurrencyPair.min_order_price_increment",
        reason=TOO_LONG_TO_WRITE,
    )

    rebuilt = pickle.loads(pickle.dumps(error))  # noqa: S301 -- loads only what it dumped

    assert type(rebuilt) is UnusableCryptoDataError
    assert (rebuilt.args, vars(rebuilt)) == (error.args, vars(error))


def test_the_data_error_takes_keywords_only():
    parameters = list(inspect.signature(UnusableCryptoDataError).parameters.values())

    assert [(p.name, p.kind) for p in parameters] == [
        (name, KEYWORD) for name in ("symbol", "pair_id", "field", "reason")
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
    with pytest.raises(LoginRequiredError, match=r"can only be called when logged in$"):
        call(logged_out_client)

    assert http.calls == []


# The slot keeps no state and adds no client doc


def test_the_slot_adds_no_client_doc_and_sets_up_no_state():
    state = mock.create_autospec(ClientState, instance=True)

    _crypto.construct(state)

    assert state.mock_calls == []
    assert _crypto.CLIENT_DOC == ""
