"""The POST each order and cancel function sends: method, URL and body, as they are today.

The bodies were recorded from the code against the fakes in ``tests/conftest.py``.
``ref_id`` (a fresh UUID) and ``bid_ask_timestamp`` (the current time) differ on every
call, so they are checked by format and compared as placeholders.
"""

import logging
import re
from collections.abc import Callable
from typing import Any

import pytest
import responses
from responses import matchers

import greenrobin_stocks as rh
from tests.conftest import (
    ACCOUNT_URL,
    API,
    EXPIRATION,
    INSTRUMENT_URL,
    NUMMUS,
    OPTION_ID,
    PUT_OPTION_ID,
    QUOTE,
    SYMBOL,
    UUID,
    posts,
)

pytestmark = pytest.mark.unit

REF_ID = "<ref_id>"
TIMESTAMP = "<timestamp>"
TIMESTAMP_FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}$")
ORDER_REPLY = {"id": "77777777-7777-4777-8777-777777777777", "state": "queued"}

SPREAD = [
    {
        "expirationDate": EXPIRATION,
        "strike": "200",
        "optionType": "call",
        "effect": "open",
        "action": "buy",
        "ratio_quantity": 1,
    },
    {
        "expirationDate": EXPIRATION,
        "strike": "200",
        "optionType": "put",
        "effect": "open",
        "action": "sell",
        "ratio_quantity": 1,
    },
]

CALLS: dict[str, Callable[[], Any]] = {
    "order_buy_market": lambda: rh.order_buy_market("aapl", 2),
    "order_sell_market": lambda: rh.order_sell_market("aapl", 2),
    "order_buy_limit": lambda: rh.order_buy_limit("aapl", 2, 140.555),
    "order_sell_limit": lambda: rh.order_sell_limit("aapl", 2, 160.555),
    "order_buy_stop_loss": lambda: rh.order_buy_stop_loss("aapl", 2, 155.555),
    "order_sell_stop_loss": lambda: rh.order_sell_stop_loss("aapl", 2, 145.555),
    "order_buy_stop_limit": lambda: rh.order_buy_stop_limit("aapl", 2, 156.555, 155.555),
    "order_sell_stop_limit": lambda: rh.order_sell_stop_limit("aapl", 2, 144.555, 145.555),
    "order_buy_trailing_stop": lambda: rh.order_buy_trailing_stop("aapl", 2, 5),
    "order_sell_trailing_stop": lambda: rh.order_sell_trailing_stop(
        "aapl", 2, 3, trail_type="amount"
    ),
    "order_buy_fractional_by_quantity": lambda: rh.order_buy_fractional_by_quantity("aapl", 0.5),
    "order_sell_fractional_by_quantity": lambda: rh.order_sell_fractional_by_quantity("aapl", 0.5),
    "order_buy_fractional_by_price": lambda: rh.order_buy_fractional_by_price("aapl", 75),
    "order_sell_fractional_by_price": lambda: rh.order_sell_fractional_by_price("aapl", 75),
    "order": lambda: rh.order("aapl", 3, "buy", market_hours="extended_hours"),
    "order_buy_option_limit": lambda: rh.order_buy_option_limit(
        "open",
        "debit",
        1.25,
        "aapl",
        quantity=1,
        expiration_date=EXPIRATION,
        strike="200",
        option_type="call",
    ),
    "order_sell_option_limit": lambda: rh.order_sell_option_limit(
        "close",
        "credit",
        1.75,
        "aapl",
        quantity=1,
        expiration_date=EXPIRATION,
        strike="200",
        option_type="call",
    ),
    "order_buy_option_stop_limit": lambda: rh.order_buy_option_stop_limit(
        "open",
        "debit",
        1.3,
        1.25,
        "aapl",
        quantity=1,
        expiration_date=EXPIRATION,
        strike="200",
        option_type="call",
    ),
    "order_sell_option_stop_limit": lambda: rh.order_sell_option_stop_limit(
        "close",
        "credit",
        1.7,
        1.75,
        "aapl",
        quantity=1,
        expiration_date=EXPIRATION,
        strike="200",
        option_type="call",
    ),
    "order_option_spread": lambda: rh.order_option_spread("debit", 0.5, "aapl", 1, SPREAD),
    "order_buy_crypto_by_price": lambda: rh.order_buy_crypto_by_price("btc", 100),
    "order_sell_crypto_by_price": lambda: rh.order_sell_crypto_by_price("btc", 100),
    "order_buy_crypto_by_quantity": lambda: rh.order_buy_crypto_by_quantity("btc", 0.01),
    "order_sell_crypto_by_quantity": lambda: rh.order_sell_crypto_by_quantity("btc", 0.01),
    "order_buy_crypto_limit": lambda: rh.order_buy_crypto_limit("btc", 0.01, 59000),
    "order_sell_crypto_limit": lambda: rh.order_sell_crypto_limit("btc", 0.01, 61000),
    "order_buy_crypto_limit_by_price": lambda: rh.order_buy_crypto_limit_by_price(
        "btc", 100, 50000
    ),
    "order_sell_crypto_limit_by_price": lambda: rh.order_sell_crypto_limit_by_price(
        "btc", 100, 50000
    ),
    "order_crypto": lambda: rh.order_crypto("btc", "buy", 0.01),
}

EXPECTED = {
    "order_buy_market": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 150.12,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_market": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "market",
        },
    ),
    "order_buy_limit": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 140.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "stop_price": None,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_limit": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "price": 160.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "stop_price": None,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_buy_stop_loss": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 155.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "stop_price": 155.56,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_sell_stop_loss": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "stop_price": 145.56,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "market",
        },
    ),
    "order_buy_stop_limit": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 156.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "stop_price": 155.56,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_sell_stop_limit": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "price": 144.56,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "stop_price": 145.56,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_buy_trailing_stop": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "price": 165.38,
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "buy",
            "stop_price": 157.5,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trailing_peg": {"percentage": "5.0", "type": "percentage"},
            "trigger": "stop",
            "type": "market",
        },
    ),
    "order_sell_trailing_stop": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "quantity": 2,
            "ref_id": REF_ID,
            "side": "sell",
            "stop_price": 147.0,
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trailing_peg": {"price": {"amount": 3.0, "currency_code": "USD"}, "type": "price"},
            "trigger": "stop",
            "type": "market",
        },
    ),
    "order_buy_fractional_by_quantity": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 150.12,
            "quantity": 0.5,
            "ref_id": REF_ID,
            "side": "buy",
            "symbol": "AAPL",
            "time_in_force": "gfd",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_fractional_by_quantity": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "quantity": 0.5,
            "ref_id": REF_ID,
            "side": "sell",
            "symbol": "AAPL",
            "time_in_force": "gfd",
            "trigger": "immediate",
            "type": "market",
        },
    ),
    "order_buy_fractional_by_price": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "preset_percent_limit": "0.05",
            "price": 150.12,
            "quantity": 0.4996,
            "ref_id": REF_ID,
            "side": "buy",
            "symbol": "AAPL",
            "time_in_force": "gfd",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_fractional_by_price": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "regular_hours",
            "order_form_version": 4,
            "quantity": 0.5004,
            "ref_id": REF_ID,
            "side": "sell",
            "symbol": "AAPL",
            "time_in_force": "gfd",
            "trigger": "immediate",
            "type": "market",
        },
    ),
    "order": (
        "https://api.robinhood.com/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "ask_price": 150.12,
            "bid_ask_timestamp": TIMESTAMP,
            "bid_price": 149.88,
            "extended_hours": False,
            "instrument": "https://api.robinhood.com/instruments/11111111-1111-4111-8111-111111111111/",
            "market_hours": "extended_hours",
            "order_form_version": 4,
            "price": 150.12,
            "quantity": 3,
            "ref_id": REF_ID,
            "side": "buy",
            "symbol": "AAPL",
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_buy_option_limit": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "debit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "open",
                    "ratio_quantity": 1,
                    "side": "buy",
                }
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 1.25,
            "quantity": 1,
            "ref_id": REF_ID,
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_sell_option_limit": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "credit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "close",
                    "ratio_quantity": 1,
                    "side": "sell",
                }
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 1.75,
            "quantity": 1,
            "ref_id": REF_ID,
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_buy_option_stop_limit": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "debit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "open",
                    "ratio_quantity": 1,
                    "side": "buy",
                }
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 1.3,
            "quantity": 1,
            "ref_id": REF_ID,
            "stop_price": 1.25,
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_sell_option_stop_limit": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "credit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "close",
                    "ratio_quantity": 1,
                    "side": "sell",
                }
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 1.7,
            "quantity": 1,
            "ref_id": REF_ID,
            "stop_price": 1.75,
            "time_in_force": "gtc",
            "trigger": "stop",
            "type": "limit",
        },
    ),
    "order_option_spread": (
        "https://api.robinhood.com/options/orders/",
        {
            "account": "https://api.robinhood.com/accounts/5QR00000/",
            "direction": "debit",
            "legs": [
                {
                    "option": "https://api.robinhood.com/options/instruments/55555555-5555-4555-8555-555555555555/",
                    "position_effect": "open",
                    "ratio_quantity": 1,
                    "side": "buy",
                },
                {
                    "option": "https://api.robinhood.com/options/instruments/66666666-6666-4666-8666-666666666666/",
                    "position_effect": "open",
                    "ratio_quantity": 1,
                    "side": "sell",
                },
            ],
            "override_day_trade_checks": False,
            "override_dtbp_checks": False,
            "price": 0.5,
            "quantity": 1,
            "ref_id": REF_ID,
            "time_in_force": "gtc",
            "trigger": "immediate",
            "type": "limit",
        },
    ),
    "order_buy_crypto_by_price": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 60000.13,
            "quantity": 0.001667,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
    "order_sell_crypto_by_price": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 59999.87,
            "quantity": 0.001667,
            "ref_id": REF_ID,
            "side": "sell",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
    "order_buy_crypto_by_quantity": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 60000.13,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
    "order_sell_crypto_by_quantity": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 59999.87,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "sell",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
    "order_buy_crypto_limit": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 59000,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "limit",
        },
    ),
    "order_sell_crypto_limit": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 61000,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "sell",
            "time_in_force": "gtc",
            "type": "limit",
        },
    ),
    "order_buy_crypto_limit_by_price": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 50000,
            "quantity": 0.002,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "limit",
        },
    ),
    "order_sell_crypto_limit_by_price": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 50000,
            "quantity": 0.002,
            "ref_id": REF_ID,
            "side": "sell",
            "time_in_force": "gtc",
            "type": "limit",
        },
    ),
    "order_crypto": (
        "https://nummus.robinhood.com/orders/",
        {
            "account_id": "44444444-4444-4444-8444-444444444444",
            "currency_pair_id": "33333333-3333-4333-8333-333333333333",
            "price": 60000.13,
            "quantity": 0.01,
            "ref_id": REF_ID,
            "side": "buy",
            "time_in_force": "gtc",
            "type": "market",
        },
    ),
}


def normalized(body: dict[str, Any]) -> dict[str, Any]:
    """The body with its per-call values checked and replaced by their placeholders."""
    body = dict(body)
    assert UUID.match(body["ref_id"]), body["ref_id"]
    body["ref_id"] = REF_ID
    if "bid_ask_timestamp" in body:
        assert TIMESTAMP_FORMAT.match(body["bid_ask_timestamp"]), body["bid_ask_timestamp"]
        body["bid_ask_timestamp"] = TIMESTAMP
    return body


def test_every_call_has_an_expected_post():
    assert set(CALLS) == set(EXPECTED)


@pytest.mark.parametrize("name", CALLS)
def test_order_sends_its_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    name: str,
    http: responses.RequestsMock,
    logged_in: None,
    stock_api: None,
    crypto_api: None,
    option_api: None,
):
    url, body = EXPECTED[name]
    http.post(url, json=ORDER_REPLY, status=201)

    result = CALLS[name]()

    assert result == ORDER_REPLY
    [(method, sent_url, sent_body)] = posts(http)
    assert (method, sent_url) == ("POST", url)
    assert normalized(sent_body) == body


@pytest.mark.parametrize(
    ("call", "url"),
    [
        (lambda: rh.cancel_stock_order("ORDER1"), f"{API}/orders/ORDER1/cancel/"),
        (lambda: rh.cancel_option_order("ORDER1"), f"{API}/options/orders/ORDER1/cancel/"),
        (lambda: rh.cancel_crypto_order("ORDER1"), f"{NUMMUS}/orders/ORDER1/cancel/"),
    ],
    ids=["cancel_stock_order", "cancel_option_order", "cancel_crypto_order"],
)
def test_cancel_one_order_posts_an_empty_body(
    call: Callable[[], Any], url: str, http: responses.RequestsMock, logged_in: None
):
    http.post(url, json={})

    result = call()

    assert result == {}
    assert posts(http) == [("POST", url, None)]


@pytest.mark.parametrize(
    ("call", "list_url", "cancel_key"),
    [
        (rh.cancel_all_stock_orders, f"{API}/orders/", "cancel"),
        (rh.cancel_all_option_orders, f"{API}/options/orders/", "cancel_url"),
        (rh.cancel_all_crypto_orders, f"{NUMMUS}/orders/", "cancel_url"),
    ],
    ids=["cancel_all_stock_orders", "cancel_all_option_orders", "cancel_all_crypto_orders"],
)
def test_cancel_all_posts_to_each_open_order(
    call: Callable[[], Any],
    list_url: str,
    cancel_key: str,
    http: responses.RequestsMock,
    logged_in: None,
):
    open_order = {"id": "A", cancel_key: f"{list_url}A/cancel/"}
    done_order = {"id": "B", cancel_key: None}
    http.get(list_url, json={"results": [open_order, done_order], "next": None})
    http.post(f"{list_url}A/cancel/", json={})

    result = call()

    assert result == [open_order]
    assert posts(http) == [("POST", f"{list_url}A/cancel/", None)]


@pytest.mark.parametrize(
    ("call", "direction"),
    [
        (lambda: rh.order_option_credit_spread(0.5, "aapl", 1, SPREAD), "credit"),
        (lambda: rh.order_option_debit_spread(0.5, "aapl", 1, SPREAD), "debit"),
    ],
    ids=["order_option_credit_spread", "order_option_debit_spread"],
)
def test_spread_wrapper_sends_the_spread_post(
    call: Callable[[], Any],
    direction: str,
    http: responses.RequestsMock,
    logged_in: None,
    option_api: None,
):
    http.post(f"{API}/options/orders/", json=ORDER_REPLY, status=201)

    call()

    [(method, url, body)] = posts(http)
    assert (method, url) == ("POST", f"{API}/options/orders/")
    assert body["account"] == ACCOUNT_URL
    assert body["time_in_force"] == "gtc"
    assert body["direction"] == direction
    assert [leg["option"] for leg in body["legs"]] == [
        f"{API}/options/instruments/{OPTION_ID}/",
        f"{API}/options/instruments/{PUT_OPTION_ID}/",
    ]


@pytest.mark.parametrize(
    ("extended_hours", "stop_price"),
    [(False, 142.5), (True, 143.45)],
    ids=["regular_hours", "extended_hours"],
)
def test_trailing_stop_prices_from_the_extended_hours_trade_only_with_extended_hours(
    extended_hours: bool,
    stop_price: float,
    http: responses.RequestsMock,
    logged_in: None,
    caplog: pytest.LogCaptureFixture,
):
    quote = QUOTE | {
        "last_trade_price": "150.000000",
        "last_extended_hours_trade_price": "151.000000",
    }
    http.get(
        f"{API}/quotes/",
        match=[matchers.query_param_matcher({"symbols": SYMBOL})],
        json={"results": [quote]},
    )
    http.get(
        f"{API}/instruments/",
        match=[matchers.query_param_matcher({"symbol": SYMBOL})],
        json={"results": [{"url": INSTRUMENT_URL}]},
    )
    http.get(
        f"{API}/accounts/",
        match=[matchers.query_param_matcher({"default_to_all_accounts": "true"})],
        json={"results": [{"url": ACCOUNT_URL}]},
    )
    http.post(f"{API}/orders/", json=ORDER_REPLY, status=201)

    rh.order_sell_trailing_stop("aapl", 2, 5, extended_hours=extended_hours)

    [(_, _, body)] = posts(http)
    assert body["stop_price"] == stop_price
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []


# A failed request raises these exceptions today; #6 changes how a failed request reports.


@pytest.mark.parametrize(
    ("call", "list_url"),
    [
        (rh.get_all_open_stock_orders, f"{API}/orders/"),
        (rh.get_all_open_option_orders, f"{API}/options/orders/"),
        (rh.get_all_open_crypto_orders, f"{NUMMUS}/orders/"),
        (rh.cancel_all_stock_orders, f"{API}/orders/"),
        (rh.cancel_all_option_orders, f"{API}/options/orders/"),
        (rh.cancel_all_crypto_orders, f"{NUMMUS}/orders/"),
    ],
    ids=[
        "get_all_open_stock_orders",
        "get_all_open_option_orders",
        "get_all_open_crypto_orders",
        "cancel_all_stock_orders",
        "cancel_all_option_orders",
        "cancel_all_crypto_orders",
    ],
)
def test_open_orders_raise_type_error_when_the_orders_request_fails(
    call: Callable[[], Any], list_url: str, http: responses.RequestsMock, logged_in: None
):
    http.get(list_url, status=500)

    with pytest.raises(TypeError):
        call()


def test_find_stock_orders_raises_type_error_when_the_orders_request_fails(
    http: responses.RequestsMock, logged_in: None
):
    http.get(f"{API}/orders/", status=500)

    with pytest.raises(TypeError):
        rh.find_stock_orders(state="filled")


@pytest.mark.parametrize(
    "call",
    [
        lambda: rh.order_buy_market("aapl", 2),
        lambda: rh.order_buy_fractional_by_price("aapl", 75),
        lambda: rh.order_sell_trailing_stop("aapl", 2, 5),
    ],
    ids=["order", "order_buy_fractional_by_price", "order_trailing_stop"],
)
def test_order_raises_type_error_when_the_quote_request_fails(
    call: Callable[[], Any], http: responses.RequestsMock, logged_in: None
):
    http.get(f"{API}/quotes/", status=500)

    with pytest.raises(TypeError):
        call()
