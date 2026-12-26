"""Every public read's choice argument that isn't a ``str`` raises ``TypeError`` (rule A-7).

The order areas' type rule, made true of the reads: a choice given ``5`` raises ``TypeError``
naming the argument and the type, never the value, and nothing is sent. A required choice
refuses ``None`` the same way; an optional one keeps reading with it. A ``str`` outside a
read's list keeps the ``ValueError`` it raised before.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, StockQuote
from greenrobin_stocks._market_data import price_or_no_price, select_price
from greenrobin_stocks._models.base import build
from tests.conftest import API, QUOTE, SYMBOL, HttpMock
from tests.crypto_trading_api.support import keyed

pytestmark = pytest.mark.unit

EXPIRATION = "2026-01-02"
STRIKE = "100"

# Each read choice: its case id, the argument's name, and a call giving it a value.
Call = Callable[[Any, object], object]
STOCK: dict[str, Call] = {
    "interval": lambda c, v: c.get_stock_historicals(SYMBOL, interval=v),
    "span": lambda c, v: c.get_stock_historicals(SYMBOL, span=v),
    "bounds": lambda c, v: c.get_stock_historicals(SYMBOL, bounds=v),
}
CRYPTO: dict[str, Call] = {
    "interval": lambda c, v: c.get_crypto_historicals("BTC", interval=v),
    "span": lambda c, v: c.get_crypto_historicals("BTC", span=v),
    "bounds": lambda c, v: c.get_crypto_historicals("BTC", bounds=v),
}
OPTION: dict[str, Call] = {
    "interval": lambda c, v: c.get_option_historicals(
        SYMBOL, EXPIRATION, STRIKE, "call", interval=v
    ),
    "span": lambda c, v: c.get_option_historicals(SYMBOL, EXPIRATION, STRIKE, "call", span=v),
    "bounds": lambda c, v: c.get_option_historicals(SYMBOL, EXPIRATION, STRIKE, "call", bounds=v),
}


def portfolio(client: Any, value: object) -> object:
    return client.get_historical_portfolio(span=value)


def profit(client: Any, value: object) -> object:
    return client.find_options_by_specific_profitability(SYMBOL, type_profit=value)


def bank(client: Any, value: object) -> object:
    return client.get_bank_transfers(direction=value)


def price(client: Any, value: object) -> object:
    return client.get_latest_price(SYMBOL, price_type=value)


# Rows 1 to 4 and 7: a choice with a default, so None is no choice and is refused.
REQUIRED: list[tuple[str, str, Call]] = [
    *((f"stock-{name}", name, call) for name, call in STOCK.items()),
    *((f"crypto-{name}", name, call) for name, call in CRYPTO.items()),
    *((f"option-{name}", name, call) for name, call in OPTION.items()),
    ("portfolio-span", "span", portfolio),
    ("profitability-type_profit", "type_profit", profit),
]
# The option methods' argument refusals lead with the method called; the others don't.
LEADS = {
    **{f"option-{name}": "get_option_historicals(): " for name in OPTION},
    "profitability-type_profit": "find_options_by_specific_profitability(): ",
}
# Rows 5 and 6: None is the default and reads.
OPTIONAL: list[tuple[str, str, Call]] = [
    ("bank-direction", "direction", bank),
    ("price-price_type", "price_type", price),
]


def _keyed(client: Any) -> Any:
    """``client`` holding the fake Crypto Trading API keys, untyped so any value can be passed."""
    return keyed(client)


def _option_type(method: str, *leading: object) -> Call:
    return lambda c, v: getattr(c, method)(SYMBOL, *leading, option_type=v)


def _crypto_api_filter(name: str) -> Call:
    return lambda c, v: _keyed(c).get_all_crypto_api_orders(**{name: v})


# Rows 8 to 10, which raised TypeError already.
ALREADY: list[tuple[str, str, Call]] = [
    ("find_tradable_options", "option_type", _option_type("find_tradable_options")),
    (
        "find_options_by_expiration",
        "option_type",
        _option_type("find_options_by_expiration", EXPIRATION),
    ),
    (
        "find_options_by_expiration_and_strike",
        "option_type",
        _option_type("find_options_by_expiration_and_strike", EXPIRATION, STRIKE),
    ),
    ("find_options_by_strike", "option_type", _option_type("find_options_by_strike", STRIKE)),
    (
        "get_option_instrument_data",
        "option_type",
        lambda c, v: c.get_option_instrument_data(SYMBOL, EXPIRATION, STRIKE, v),
    ),
    (
        "get_option_market_data",
        "option_type",
        lambda c, v: c.get_option_market_data(SYMBOL, EXPIRATION, STRIKE, v),
    ),
    (
        "get_option_historicals",
        "option_type",
        lambda c, v: c.get_option_historicals(SYMBOL, EXPIRATION, STRIKE, v),
    ),
    (
        "find_options_by_specific_profitability",
        "option_type",
        _option_type("find_options_by_specific_profitability"),
    ),
    ("get_top_movers_sp500", "direction", lambda c, v: c.get_top_movers_sp500(v)),
    *(
        (
            f"get_all_crypto_api_orders-{name}",
            name,
            _crypto_api_filter(name),
        )
        for name in ("side", "order_type", "state")
    ),
    (
        "get_crypto_api_estimated_price",
        "side",
        lambda c, v: _keyed(c).get_crypto_api_estimated_price("BTC-USD", "1", v),
    ),
]
EVERY = [*REQUIRED, *OPTIONAL, *ALREADY]


def _ids(cases: list[tuple[str, str, Call]]) -> list[str]:
    return [case_id for case_id, _, _ in cases]


@pytest.mark.parametrize(("case_id", "name", "call"), EVERY, ids=_ids(EVERY))
def test_a_choice_that_isnt_a_str_raises_type_error_naming_it_and_sends_nothing(
    client: Client, http: HttpMock, case_id: str, name: str, call: Call
):
    with pytest.raises(TypeError) as raised:
        call(client, 5)

    message = str(raised.value)
    assert name in message, case_id
    assert "int" in message, case_id
    assert "5" not in message, case_id
    assert http.calls == []


@pytest.mark.parametrize(("case_id", "name", "call"), REQUIRED, ids=_ids(REQUIRED))
def test_none_for_a_choice_with_a_default_raises_the_type_error_and_sends_nothing(
    client: Client, http: HttpMock, case_id: str, name: str, call: Call
):
    with pytest.raises(TypeError) as raised:
        call(client, None)

    assert str(raised.value) == f"{LEADS.get(case_id, '')}{name} must be a str, not NoneType", (
        case_id
    )
    assert http.calls == []


# A str outside each list keeps the ValueError text it had.

STOCK_LISTS = {
    "interval": "'5minute', '10minute', 'hour', 'day', 'week'",
    "span": "'day', 'week', 'month', '3month', 'year', '5year'",
    "bounds": "'regular', 'extended', 'trading'",
}
CRYPTO_LISTS = {
    "interval": "'minute', '15second', '5minute', '10minute', 'hour', 'day', 'week'",
    "span": "'hour', 'day', 'week', 'month', '3month', 'year', '5year'",
    "bounds": "'24_7', 'extended', 'regular', 'trading'",
}
OPTION_LISTS = {
    "interval": "'5minute', '10minute', 'hour', 'day', 'week'",
    "span": "'day', 'week', 'year', '5year'",
    "bounds": "'extended', 'regular', 'trading'",
}
KEPT_MESSAGES: list[tuple[str, Call, str]] = [
    *(
        (f"stock-{name}", call, f"{name} must be one of {STOCK_LISTS[name]}, not 'Zz'")
        for name, call in STOCK.items()
    ),
    *(
        (f"crypto-{name}", call, f"{name} must be one of {CRYPTO_LISTS[name]}, not 'Zz'")
        for name, call in CRYPTO.items()
    ),
    *(
        (f"option-{name}", call, f"{name} must be one of {OPTION_LISTS[name]}, not 'Zz'")
        for name, call in OPTION.items()
    ),
    (
        "portfolio-span",
        portfolio,
        "span must be one of 'day', 'week', 'month', '3month', 'ytd', 'year', 'all', not 'Zz'",
    ),
    ("bank-direction", bank, "direction must be None or 'received', not 'Zz'"),
    ("price-price_type", price, "price_type must be 'ask_price', 'bid_price' or None, not 'Zz'"),
    (
        "profitability-type_profit",
        profit,
        "type_profit must be 'chance_of_profit_short' or 'chance_of_profit_long', not 'Zz'",
    ),
]


@pytest.mark.parametrize(
    ("case_id", "call", "message"), KEPT_MESSAGES, ids=[case[0] for case in KEPT_MESSAGES]
)
def test_a_str_outside_the_list_keeps_its_value_error_text(
    client: Client, http: HttpMock, case_id: str, call: Call, message: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        call(client, "Zz")

    assert str(raised.value) == LEADS.get(case_id, "") + message, case_id
    assert http.calls == []


@pytest.mark.parametrize(("direction", "type_name"), [(1, "int"), (True, "bool"), ([], "list")])
def test_a_bank_direction_that_isnt_a_str_names_its_type_only(
    client: Client, http: HttpMock, direction: object, type_name: str
):
    with pytest.raises(TypeError) as raised:
        bank(client, direction)

    assert raised.value.args == (f"direction must be a str, not {type_name}",)
    assert http.calls == []


@pytest.mark.parametrize("pick", [select_price, price_or_no_price])
def test_the_shared_price_picks_refuse_a_price_type_that_isnt_a_str(pick: Callable[..., object]):
    record = build(StockQuote, QUOTE)

    with pytest.raises(TypeError) as raised:
        pick(record, price_type=5)

    assert str(raised.value) == "price_type must be a str, not int"


# The optional choices still read with None, and with an accepted str.


@pytest.mark.parametrize(
    ("direction", "url"),
    [(None, f"{API}/ach/transfers/"), ("received", f"{API}/ach/received/transfers/")],
)
def test_bank_transfers_read_with_none_and_received(
    client: Client, http: HttpMock, direction: str | None, url: str
):
    http.get(url, json={"results": [], "next": None})

    assert client.get_bank_transfers(direction=direction) == []  # pyright: ignore[reportArgumentType]
    assert [str(call.request.url.copy_with(query=None)) for call in http.calls] == [url]


@pytest.mark.usefixtures("stock_api")
@pytest.mark.parametrize(
    ("price_type", "price"), [(None, "150.000000"), ("bid_price", "149.876543")]
)
def test_the_latest_price_reads_with_none_and_an_accepted_price_type(
    client: Client, price_type: str | None, price: str
):
    prices = client.get_latest_price(SYMBOL, price_type=price_type)  # pyright: ignore[reportArgumentType]

    assert [str(value) for value in prices] == [price]
    assert QUOTE[price_type or "last_trade_price"] == price
