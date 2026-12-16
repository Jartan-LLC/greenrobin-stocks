"""Synthetic dxLink messages and Robinhood answers, in the shapes Robinhood's stream sends.

Every value is made up. The message shapes: ``AUTH_STATE`` with its ``state``,
``CHANNEL_OPENED`` and ``CHANNEL_CLOSED`` on the feed channel, ``FEED_CONFIG``, ``FEED_DATA``
whose ``data`` lists full-format ``Quote`` events, ``KEEPALIVE`` and ``ERROR`` with its
``error`` and ``message``; the token read's answer nests ``token`` and ``wss_url`` under
``data.data``.
"""

import json
from typing import Any

from tests.conftest import API

SYMBOLS = ("AAPL", "MSFT")
STREAM_TOKEN = "strm-Gq4Vz8"  # noqa: S105 -- synthetic
WSS_URL = "wss://api.robinhood.com/marketdata/streaming/legend/v2/"
STREAM_URL = WSS_URL.replace("wss://", "https://", 1)
TOKEN_URL = f"{API}/marketdata/token/v1/"
QUOTES_URL = f"{API}/quotes/"
INSTRUMENT_IDS = {
    "AAPL": "a1a1a1a1-0000-4000-8000-000000000001",
    "MSFT": "a1a1a1a1-0000-4000-8000-000000000002",
    "SPY": "a1a1a1a1-0000-4000-8000-000000000003",
}


def text(message: dict[str, Any]) -> str:
    """One message as the server sends it, a JSON text."""
    return json.dumps(message)


def subscribes(sent: str) -> bool:
    """Whether ``sent``, a message the client sent, is its ``FEED_SUBSCRIPTION``; never raises."""
    try:
        message: object = json.loads(sent)
    except ValueError:
        return False
    match message:
        case {"type": "FEED_SUBSCRIPTION"}:
            return True
        case _:
            return False


UNAUTHORIZED = text({"type": "AUTH_STATE", "channel": 0, "state": "UNAUTHORIZED"})
AUTHORIZED = text({"type": "AUTH_STATE", "channel": 0, "state": "AUTHORIZED"})
SETUP = text({"type": "SETUP", "channel": 0, "keepaliveTimeout": 60, "version": "1.0-synthetic"})
CHANNEL_OPENED = text({"type": "CHANNEL_OPENED", "channel": 1, "service": "FEED", "parameters": {}})
FEED_CONFIG = text(
    {"type": "FEED_CONFIG", "channel": 1, "aggregationPeriod": 0.25, "dataFormat": "FULL"}
)
KEEPALIVE = text({"type": "KEEPALIVE", "channel": 0})
CHANNEL_CLOSED = text({"type": "CHANNEL_CLOSED", "channel": 1})
# What the server sends before the call returns: its initial state, the
# authorization, the server's own SETUP and the opened channel.
HANDSHAKE = (UNAUTHORIZED, SETUP, AUTHORIZED, CHANNEL_OPENED)


# A number whose exponent is beyond what a Decimal holds, and two messages carrying it, as
# raw text: ``json.dumps`` can't write such a number.
HUGE_EXPONENT = "1E+99999999999999999999999"
HUGE_IN_SETUP = f'{{"type": "SETUP", "channel": 0, "keepaliveTimeout": {HUGE_EXPONENT}}}'
HUGE_BID_PRICE = (
    '{"type": "FEED_DATA", "channel": 1, "data": '
    f'[{{"eventType": "Quote", "eventSymbol": "AAPL", "bidPrice": {HUGE_EXPONENT}}}]}}'
)


def quote(symbol: str = "AAPL", **fields: Any) -> dict[str, Any]:
    """A full-format ``Quote`` event for ``symbol``, with ``fields`` by their event keys."""
    return {"eventType": "Quote", "eventSymbol": symbol, **fields}


def feed_data(*events: Any) -> str:
    """A ``FEED_DATA`` message on the feed channel carrying ``events``, in order."""
    return text({"type": "FEED_DATA", "channel": 1, "data": list(events)})


def error(kind: str, message: str) -> str:
    """An ``ERROR`` message: ``kind`` is its ``error``, ``message`` its free text."""
    return text({"type": "ERROR", "channel": 0, "error": kind, "message": message})


def token_answer(token: object = STREAM_TOKEN) -> dict[str, Any]:
    """The token read's answer holding ``token``."""
    return {
        "status": "SUCCESS",
        "data": {
            "status": "SUCCESS",
            "data": {
                "token": token,
                "wss_url": WSS_URL,
                "dxfeed_id": "synthetic-dxfeed",
                "expiration": "2026-11-18T23:59:59Z",
                "ttl_ms": "86400000",
            },
        },
    }


def quotes_answer(symbols: tuple[str, ...], unknown: tuple[str, ...] = ()) -> dict[str, Any]:
    """The quotes read's answer: a quote per symbol, ``null`` for each unknown one."""
    return {
        "results": [
            None
            if symbol in unknown
            else {
                "symbol": symbol,
                "instrument_id": INSTRUMENT_IDS.get(symbol, INSTRUMENT_IDS["SPY"]),
                "instrument": f"{API}/instruments/{INSTRUMENT_IDS.get(symbol, INSTRUMENT_IDS['SPY'])}/",
                "bid_price": "1.000000",
            }
            for symbol in symbols
        ]
    }
