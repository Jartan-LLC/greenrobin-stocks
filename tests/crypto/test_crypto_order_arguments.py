"""Crypto order arguments (#59, #44): every impossible argument refused before any request.

"Before any request" is ``http.calls == []``: not even the account read is sent.
"""

import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.crypto.support import assert_nothing_logged, watch_logs

pytestmark = pytest.mark.unit

# A call of a method with one numeric argument replaced; the others are valid.
Slot = Callable[[Client, Any], object]


def slot(call: Slot) -> Slot:
    """Return ``call`` as is, typed for the slot table."""
    return call


def on_any(call: Callable[[Any], object]) -> Callable[[Any], object]:
    """Return ``call`` as is: a call on a client typed loosely, to pass what pyright refuses."""
    return call


# Every numeric argument of every method, by the name its refusal gives.
NUMERIC_SLOTS: list[Any] = [
    pytest.param(
        slot(lambda c, v: c.order_buy_crypto_by_quantity("DOGE", v)),
        "quantity",
        id="buy_by_quantity-quantity",
    ),
    pytest.param(
        slot(lambda c, v: c.order_sell_crypto_by_quantity("DOGE", v)),
        "quantity",
        id="sell_by_quantity-quantity",
    ),
    pytest.param(
        slot(lambda c, v: c.order_buy_crypto_by_price("DOGE", v)),
        "amount_in_dollars",
        id="buy_by_price-amount_in_dollars",
    ),
    pytest.param(
        slot(lambda c, v: c.order_sell_crypto_by_price("DOGE", v)),
        "amount_in_dollars",
        id="sell_by_price-amount_in_dollars",
    ),
    pytest.param(
        slot(lambda c, v: c.order_buy_crypto_limit("DOGE", v, "0.01")),
        "quantity",
        id="buy_limit-quantity",
    ),
    pytest.param(
        slot(lambda c, v: c.order_buy_crypto_limit("DOGE", "10", v)),
        "limit_price",
        id="buy_limit-limit_price",
    ),
    pytest.param(
        slot(lambda c, v: c.order_sell_crypto_limit("DOGE", v, "0.01")),
        "quantity",
        id="sell_limit-quantity",
    ),
    pytest.param(
        slot(lambda c, v: c.order_sell_crypto_limit("DOGE", "10", v)),
        "limit_price",
        id="sell_limit-limit_price",
    ),
    pytest.param(
        slot(lambda c, v: c.order_buy_crypto_limit_by_price("DOGE", v, "0.05")),
        "amount_in_dollars",
        id="buy_limit_by_price-amount_in_dollars",
    ),
    pytest.param(
        slot(lambda c, v: c.order_buy_crypto_limit_by_price("DOGE", "1", v)),
        "limit_price",
        id="buy_limit_by_price-limit_price",
    ),
    pytest.param(
        slot(lambda c, v: c.order_sell_crypto_limit_by_price("DOGE", v, "0.05")),
        "amount_in_dollars",
        id="sell_limit_by_price-amount_in_dollars",
    ),
    pytest.param(
        slot(lambda c, v: c.order_sell_crypto_limit_by_price("DOGE", "1", v)),
        "limit_price",
        id="sell_limit_by_price-limit_price",
    ),
    pytest.param(
        slot(lambda c, v: c.order_crypto("DOGE", v, "buy")),
        "quantity_or_price",
        id="order_crypto-quantity_or_price",
    ),
    pytest.param(
        slot(lambda c, v: c.order_crypto("DOGE", "10", "buy", limit_price=v)),
        "limit_price",
        id="order_crypto-limit_price",
    ),
]

# Every method, with valid arguments, as a call taking the client.
CALLS: list[Any] = [
    pytest.param(
        on_any(lambda c: c.order_buy_crypto_by_quantity("DOGE", "10")),
        id="order_buy_crypto_by_quantity",
    ),
    pytest.param(
        on_any(lambda c: c.order_sell_crypto_by_quantity("DOGE", "10")),
        id="order_sell_crypto_by_quantity",
    ),
    pytest.param(
        on_any(lambda c: c.order_buy_crypto_by_price("DOGE", "1")), id="order_buy_crypto_by_price"
    ),
    pytest.param(
        on_any(lambda c: c.order_sell_crypto_by_price("DOGE", "1")), id="order_sell_crypto_by_price"
    ),
    pytest.param(
        on_any(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.01")),
        id="order_buy_crypto_limit",
    ),
    pytest.param(
        on_any(lambda c: c.order_sell_crypto_limit("DOGE", "10", "0.01")),
        id="order_sell_crypto_limit",
    ),
    pytest.param(
        on_any(lambda c: c.order_buy_crypto_limit_by_price("DOGE", "1", "0.05")),
        id="order_buy_crypto_limit_by_price",
    ),
    pytest.param(
        on_any(lambda c: c.order_sell_crypto_limit_by_price("DOGE", "1", "0.05")),
        id="order_sell_crypto_limit_by_price",
    ),
    pytest.param(on_any(lambda c: c.order_crypto("DOGE", "10", "buy")), id="order_crypto"),
]


def refused(
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[], object],
    error: type[Exception],
    match: str,
) -> None:
    watch_logs(caplog)

    with pytest.raises(error, match=match):
        call()

    assert http.calls == []
    assert_nothing_logged(caplog)


# Floats, booleans, malformed and non-finite strings, for each numeric argument


@pytest.mark.parametrize(
    ("value", "error", "detail"),
    [
        pytest.param(
            1.5,
            TypeError,
            r"must be a Decimal, a str or an int, not float; to pass this number exactly, pass it as a string, '1\.5'",
            id="float",
        ),
        pytest.param(
            10.0, TypeError, r"must be a Decimal, a str or an int, not float", id="whole-float"
        ),
        pytest.param(True, TypeError, r"must be a Decimal, a str or an int, not bool", id="bool"),
        pytest.param(
            "1,5", ValueError, r"must be a finite decimal number, not '1,5'", id="malformed"
        ),
        pytest.param("NaN", ValueError, r"must be a finite decimal number, not 'NaN'", id="nan"),
        pytest.param(
            "Infinity",
            ValueError,
            r"must be a finite decimal number, not 'Infinity'",
            id="infinity",
        ),
        pytest.param(
            Decimal("Infinity"),
            ValueError,
            r"must be a finite decimal number",
            id="decimal-infinity",
        ),
    ],
)
@pytest.mark.parametrize(("call", "name"), NUMERIC_SLOTS)
def test_a_number_of_the_wrong_type_or_form_is_refused(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Slot,
    name: str,
    value: Any,
    error: type[Exception],
    detail: str,
):
    refused(http, caplog, lambda: call(client, value), error, rf"^{name} {detail}")


# Zero and negative numbers are refused; a zero limit price is never a market order


@pytest.mark.parametrize(
    ("value", "shown"),
    [("0", "0"), (0, "0"), ("0.000", "0.000"), ("-1", "-1"), (Decimal("-0.5"), "-0.5"), (-3, "-3")],
    ids=["zero-str", "zero-int", "zero-places", "negative-str", "negative-decimal", "negative-int"],
)
@pytest.mark.parametrize(("call", "name"), NUMERIC_SLOTS)
def test_a_number_zero_or_below_is_refused(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Slot,
    name: str,
    value: Any,
    shown: str,
):
    refused(
        http,
        caplog,
        lambda: call(client, value),
        ValueError,
        rf"^{name} must be greater than zero; got {shown}$",
    )


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            on_any(lambda c: c.order_buy_crypto_limit("DOGE", "10", None)), id="buy_limit"
        ),
        pytest.param(
            on_any(lambda c: c.order_sell_crypto_limit("DOGE", "10", None)), id="sell_limit"
        ),
        pytest.param(
            on_any(lambda c: c.order_buy_crypto_limit_by_price("DOGE", "1", None)),
            id="buy_limit_by_price",
        ),
        pytest.param(
            on_any(lambda c: c.order_sell_crypto_limit_by_price("DOGE", "1", None)),
            id="sell_limit_by_price",
        ),
    ],
)
def test_a_limit_method_refuses_none_as_its_limit_price(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, call: Callable[[Any], object]
):
    refused(
        http,
        caplog,
        lambda: call(client),
        TypeError,
        r"^limit_price must be a Decimal, a str or an int, not NoneType",
    )


# Side and amount_in outside their values; the 3.4.16 argument order


@pytest.mark.parametrize("side", ["BUY", "hold", "", 1, None])
def test_a_side_outside_buy_and_sell_is_refused(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, side: Any
):
    refused(
        http,
        caplog,
        lambda: client.order_crypto("DOGE", "10", side),
        ValueError,
        rf"^side must be 'buy' or 'sell'; got {re.escape(repr(side))}$",
    )


@pytest.mark.parametrize("amount_in", ["dollars", "Price", 1, None])
def test_an_amount_in_outside_quantity_and_price_is_refused(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, amount_in: Any
):
    refused(
        http,
        caplog,
        lambda: client.order_crypto("DOGE", "10", "buy", amount_in=amount_in),
        ValueError,
        r"^amount_in must be 'quantity' or 'price'; got ",
    )


def test_the_3_4_16_argument_order_is_refused(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    loose: Any = client
    refused(
        http,
        caplog,
        lambda: loose.order_crypto("DOGE", "buy", "1"),
        ValueError,
        r"^quantity_or_price must be a finite decimal number, not 'buy'$",
    )


def test_the_checks_run_in_order_numbers_before_side(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    refused(
        http,
        caplog,
        lambda: client.order_crypto("DOGE", "0", "hold", amount_in="dollars"),
        ValueError,
        r"^quantity_or_price must be greater than zero",
    )


# Symbol and time_in_force


@pytest.mark.parametrize(
    ("symbol", "error", "detail"),
    [
        (5, TypeError, r"^symbol must be a str, not int$"),
        (None, TypeError, r"^symbol must be a str, not NoneType$"),
        ("", ValueError, r"^symbol must name a crypto asset, got ''$"),
        ("   ", ValueError, r"^symbol must name a crypto asset, got '   '$"),
    ],
    ids=["int", "none", "empty", "blank"],
)
@pytest.mark.parametrize("call", CALLS)
def test_a_bad_symbol_is_refused(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Any], object],
    symbol: Any,
    error: type[Exception],
    detail: str,
):
    class Renamed:
        """The client, with ``"DOGE"`` replaced by the bad symbol in each call."""

        def __getattr__(self, name: str) -> Any:
            method = getattr(client, name)

            def renamed(first: Any, *rest: Any, **options: Any) -> Any:
                del first
                return method(symbol, *rest, **options)

            return renamed

    refused(http, caplog, lambda: call(Renamed()), error, detail)


@pytest.mark.parametrize(
    ("time_in_force", "error", "detail"),
    [
        (1, TypeError, r"^time_in_force must be a str, not int$"),
        (None, TypeError, r"^time_in_force must be a str, not NoneType$"),
        (b"gtc", TypeError, r"^time_in_force must be a str, not bytes$"),
        ("", ValueError, r"^time_in_force must name a time in force, got ''$"),
        ("   ", ValueError, r"^time_in_force must name a time in force, got '   '$"),
    ],
    ids=["int", "none", "bytes", "empty", "blank"],
)
@pytest.mark.parametrize("call", CALLS)
def test_a_bad_time_in_force_is_refused(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Any], object],
    time_in_force: Any,
    error: type[Exception],
    detail: str,
):
    class WithOption:
        """The client, with ``time_in_force`` added to each call."""

        def __getattr__(self, name: str) -> Any:
            method = getattr(client, name)

            def with_option(*args: Any, **options: Any) -> Any:
                return method(*args, **options, time_in_force=time_in_force)

            return with_option

    refused(http, caplog, lambda: call(WithOption()), error, detail)


@pytest.mark.parametrize("given", ["gtc", "GTC", " gtc"])
@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            slot(lambda c, v: c.order_buy_crypto_by_quantity("DOGE", "10", time_in_force=v)),
            id="order_buy_crypto_by_quantity",
        ),
        pytest.param(
            slot(lambda c, v: c.order_sell_crypto_by_quantity("DOGE", "10", time_in_force=v)),
            id="order_sell_crypto_by_quantity",
        ),
        pytest.param(
            slot(lambda c, v: c.order_buy_crypto_by_price("DOGE", "1", time_in_force=v)),
            id="order_buy_crypto_by_price",
        ),
        pytest.param(
            slot(lambda c, v: c.order_sell_crypto_by_price("DOGE", "1", time_in_force=v)),
            id="order_sell_crypto_by_price",
        ),
        *(
            pytest.param(
                slot(
                    lambda c, v, s=side, a=amount_in: c.order_crypto(
                        "DOGE", "1", s, amount_in=a, time_in_force=v
                    )
                ),
                id=f"order_crypto-{side}-{amount_in}",
            )
            for side in ("buy", "sell")
            for amount_in in ("quantity", "price")
        ),
    ],
)
def test_a_market_order_given_gtc_is_refused(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Slot,
    given: str,
):
    refused(
        http,
        caplog,
        lambda: call(client, given),
        ValueError,
        rf"^time_in_force {re.escape(repr(given))} is refused for a market order, which isn't "
        r'meant to rest: pass time_in_force="gfd"$',
    )


# Options by position, jsonify and account_number fail at the call


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            on_any(lambda c: c.order_buy_crypto_by_quantity("DOGE", "10", "gtc")),
            id="by_quantity-time_in_force",
        ),
        pytest.param(
            on_any(lambda c: c.order_sell_crypto_by_price("DOGE", "1", "gtc")),
            id="by_price-time_in_force",
        ),
        pytest.param(
            on_any(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.01", "gtc")),
            id="limit-time_in_force",
        ),
        pytest.param(
            on_any(lambda c: c.order_sell_crypto_limit_by_price("DOGE", "1", "0.05", "gtc")),
            id="limit_by_price-time_in_force",
        ),
        pytest.param(
            on_any(lambda c: c.order_crypto("DOGE", "10", "buy", "price")),
            id="order_crypto-amount_in",
        ),
        pytest.param(
            on_any(lambda c: c.order_crypto("DOGE", "10", "buy", "quantity", "0.01")),
            id="order_crypto-limit_price",
        ),
        pytest.param(
            on_any(lambda c: c.order_crypto("DOGE", "10", "buy", "quantity", None, "gtc")),
            id="order_crypto-time_in_force",
        ),
        pytest.param(
            on_any(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.01", jsonify=True)),
            id="jsonify",
        ),
        pytest.param(
            on_any(lambda c: c.order_crypto("DOGE", "10", "buy", jsonify=False)),
            id="order_crypto-jsonify",
        ),
        pytest.param(
            on_any(
                lambda c: c.order_buy_crypto_by_quantity("DOGE", "10", account_number="5SYNTHETIC")
            ),
            id="account_number",
        ),
        pytest.param(
            on_any(lambda c: c.order_crypto("DOGE", "10", "sell", account_number=None)),
            id="order_crypto-account_number",
        ),
    ],
)
def test_an_option_by_position_or_a_removed_option_fails_at_the_call(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, call: Callable[[Any], object]
):
    refused(http, caplog, lambda: call(client), TypeError, r"argument")
