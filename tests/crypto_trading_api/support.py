"""Plainly fake Crypto Trading API keys, and clients holding them, for the slot's tests.

The official-API tests import it. The API key is ``rh-api-`` and an all-zero UUID, and the
private key is the standard base64 text of a fixed 32-byte seed that spells out it is fake;
neither was ever a Robinhood key. The leak check matches planted values as substrings, so
plant ``FAKE_API_KEY`` and ``PLANTED_PRIVATE_KEY`` (the private key without its ``=``
padding): both are letters, digits and ``-`` only. A sent signature's base64 may hold ``+``
and ``/``, so plant its ``signature_segments``.

``build_keyed_client`` builds a harness client holding the fake keys, and ``assert_signed``
checks one request the mock received against the official API's signing rule. ``send`` and
``pages`` run the signed routines on a client, and ``REFUSED_PATHS`` and ``ACCEPTED_PATHS``
are the path guard's cases.
"""

import asyncio
import base64
import contextlib
import inspect
import os
import re
import stat
from collections.abc import Generator
from pathlib import Path
from typing import Any, TypeVar, overload

import httpx2
import pytest
from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey, VerifyKey

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._crypto_trading_api.keys import (
    CryptoApiKeys,
    CryptoTradingApiState,
    set_keys,
)
from greenrobin_stocks._crypto_trading_api.reads import TRADING_PAIRS_PATH
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._crypto_trading_api.signed import signed_exchange, signed_pages
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.values import Method
from tests.harness import FakeClock, Handler, build_client, run_routine
from tests.support import posix_only

_T = TypeVar("_T")
_SyncT = TypeVar("_SyncT", bound=Client)
_AsyncT = TypeVar("_AsyncT", bound=AsyncClient)

FAKE_API_KEY = "rh-api-00000000-0000-0000-0000-000000000000"
FAKE_SEED = b"greenrobin-stocks-fake-seed-0001"
FAKE_PRIVATE_KEY = "Z3JlZW5yb2Jpbi1zdG9ja3MtZmFrZS1zZWVkLTAwMDE="
FAKE_VERIFY_KEY: VerifyKey = SigningKey(FAKE_SEED).verify_key
PLANTED_PRIVATE_KEY = FAKE_PRIVATE_KEY.rstrip("=")

# The message as the official API's docs define it: the API key, the timestamp, the path with
# its query, the method and the body, joined with no separator.
KNOWN_BODY = b'{"symbol":"BTC-USD","side":"buy","quantity":"0.0001"}'
KNOWN_PATH = "/api/v1/crypto/trading/orders/?limit=2"
KNOWN_MESSAGE = (
    b"rh-api-00000000-0000-0000-0000-000000000000"
    b"1700000000"
    b"/api/v1/crypto/trading/orders/?limit=2"
    b"POST" + KNOWN_BODY
)
# Signed once over KNOWN_MESSAGE with the fake seed, apart from the library; Ed25519 signing
# is deterministic, so the same key and message always give this signature.
KNOWN_SIGNATURE = (
    "/skayIK6JT0bLnTdwc/mhPYNxr+qgqbbGCs+NElBBSAf64XPxHvHtKQfYwAXeZ9WuKVK3dvKx+78W22KL7pSBA=="
)

# A second fake pair, to replace the first.
OTHER_API_KEY = "rh-api-11111111-1111-1111-1111-111111111111"
OTHER_SEED = b"greenrobin-stocks-fake-seed-0002"
OTHER_PRIVATE_KEY = "Z3JlZW5yb2Jpbi1zdG9ja3MtZmFrZS1zZWVkLTAwMDI="

posix_modes = posix_only("POSIX file modes")


def clients_in(**settings: Any) -> tuple[type[Client], type[AsyncClient]]:
    """The client pair, each built with ``settings`` as constructor keywords."""

    class SettingsClient(Client):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**settings, **kwargs)

    class AsyncSettingsClient(AsyncClient):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**settings, **kwargs)

    return SettingsClient, AsyncSettingsClient


def held(client: Client | AsyncClient) -> CryptoApiKeys | None:
    """The keys ``client`` holds, or ``None``."""
    return client._state.get(CryptoTradingApiState).keys


def finish(result: _T) -> _T:
    """``result``, or, for an ``AsyncClient`` method's coroutine, what awaiting it gives."""
    if inspect.iscoroutine(result):
        return asyncio.run(result)  # pyright: ignore[reportUnknownVariableType]
    return result


def mode(path: Path) -> int:
    """The permission bits of ``path``."""
    return stat.S_IMODE(path.stat().st_mode)


@contextlib.contextmanager
def umask(value: int) -> Generator[None, None, None]:
    """Set the process umask to ``value`` while the block runs."""
    previous = os.umask(value)
    try:
        yield
    finally:
        os.umask(previous)


@overload
def build_keyed_client(
    cls: type[_SyncT], *, handler: Handler, logged_in: bool = True, clock: FakeClock | None = None
) -> _SyncT: ...


@overload
def build_keyed_client(
    cls: type[_AsyncT], *, handler: Handler, logged_in: bool = True, clock: FakeClock | None = None
) -> _AsyncT: ...


def build_keyed_client(
    cls: type[Client] | type[AsyncClient],
    *,
    handler: Handler,
    logged_in: bool = True,
    clock: FakeClock | None = None,
) -> Client | AsyncClient:
    """Build a harness client of ``cls``, as ``build_client`` does, holding the fake keys.

    Takes ``build_client``'s arguments except ``stream``. Its caller closes its httpx2
    client (``client._state.http``), as for ``build_client``.

    Returns:
        The new client, holding ``FAKE_API_KEY`` and ``FAKE_PRIVATE_KEY``.
    """
    client = build_client(cls, handler=handler, logged_in=logged_in, clock=clock)
    set_keys(client._state, FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def keyed(client: Client) -> Client:
    """``client``, now holding the fake keys."""
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def send(client: Client, method: Method, path: object, **parts: object) -> JSONValue | None:
    """Run ``signed_exchange`` on ``client`` and return the decoded answer."""
    return run_routine(client, signed_exchange(client._state, method, path, **parts)).value  # pyright: ignore[reportArgumentType]


def pages(client: Client, path: object, **parts: object) -> list[JSONValue]:
    """Run ``signed_pages`` on ``client`` and return every page's items."""
    return run_routine(client, signed_pages(client._state, path, **parts))  # pyright: ignore[reportArgumentType]


# The path guard's cases: each refused path with the exception it raises, and paths it must
# let through. A planted account number in a refused path's query must never reach a message.
PLANTED_NUMBER = "PLANTED-7Q3"
REFUSED_PATHS = [
    pytest.param(None, TypeError, id="none"),
    pytest.param(b"/api/v1/", TypeError, id="bytes"),
    pytest.param("/api/v1/x y/", ValueError, id="space"),
    pytest.param("/api/v1/\u00e9/", ValueError, id="non-ascii"),
    pytest.param("/api/v1/x/#frag", ValueError, id="fragment"),
    pytest.param("/api/../admin/", ValueError, id="dot-dot"),
    pytest.param("/api/./v1/", ValueError, id="dot"),
    pytest.param("/api/v1/..", ValueError, id="trailing-dot-dot"),
    pytest.param("/api//../x", ValueError, id="empty-then-dot-dot"),
    pytest.param("/api/%2e%2e/x", ValueError, id="encoded-dot-dot"),
    pytest.param("/api/%2E./x", ValueError, id="mixed-encoded-dot-dot"),
    pytest.param("/api/..%2fadmin/", ValueError, id="encoded-slash"),
    pytest.param("/api/%2e%2e%2fadmin/", ValueError, id="encoded-dot-dot-slash"),
    pytest.param("/api/..\\admin/", ValueError, id="backslash"),
    pytest.param("/api/v1%2Fx/", ValueError, id="upper-encoded-slash"),
    pytest.param("/api/v1%5Cx/", ValueError, id="encoded-backslash"),
    pytest.param("/api/..;/admin/", ValueError, id="dot-dot-path-parameter"),
    pytest.param("/api/v1;x=1/trading/", ValueError, id="path-parameter"),
    pytest.param("/api/%252e%252e/x", ValueError, id="double-encoded-dot-dot"),
    pytest.param("/api/v1%252Fx/", ValueError, id="double-encoded-slash"),
    pytest.param("/api/v1/%25/", ValueError, id="encoded-percent"),
    pytest.param("/api/%%32%65%%32%65/x", ValueError, id="percent-escaped-dot-dot"),
    pytest.param("/api/v1/a%zz/", ValueError, id="bare-percent"),
    pytest.param("/api/%2e%2e%3b/v2", ValueError, id="encoded-dot-dot-semicolon"),
    pytest.param("/api/..%3b/admin/", ValueError, id="dot-dot-encoded-semicolon"),
    pytest.param("/api/v1/%3B/x", ValueError, id="upper-encoded-semicolon"),
    pytest.param("/api/a/%2e%2e%3f/x", ValueError, id="encoded-question-mark"),
    pytest.param("/api/a%00b/", ValueError, id="encoded-nul"),
    pytest.param("/api/a%09b/", ValueError, id="encoded-tab"),
    pytest.param("/api/a%0d%0ab/", ValueError, id="encoded-crlf"),
    pytest.param("/api/%c0%ae%c0%ae/x", ValueError, id="overlong-dot"),
    pytest.param("/api/v1/x%20y/", ValueError, id="encoded-space"),
    pytest.param("/api/v1/%C3%A9/", ValueError, id="encoded-non-ascii"),
    pytest.param("/api/v1/x%41/", ValueError, id="encoded-letter"),
    pytest.param("/api/v1/x:y/", ValueError, id="colon"),
    pytest.param("/api/" + "a" * 70_000, ValueError, id="over-long"),
    pytest.param(f"/api/../x/?account_number={PLANTED_NUMBER}", ValueError, id="planted-dot-dot"),
    pytest.param(
        f"/api/..;/x/?account_number={PLANTED_NUMBER}", ValueError, id="planted-semicolon"
    ),
    pytest.param(
        f"/api/%252e%252e/x/?account_number={PLANTED_NUMBER}",
        ValueError,
        id="planted-double-encoded",
    ),
]
ACCEPTED_PATHS = [
    "/api/.../x/",
    "/api/..x/",
    "/api/v2/crypto/marketdata/best_bid_ask/BTC-USD_x~1/",
    "/api/v1/x/?a=../b",
    "/api/v1/x/?a=%2f",
    "/api/v1/x/?a=1;b=2",
    "/api/v1/x/?a=%2525",
    "/api/v1/crypto/trading/orders/?account_number=X1&limit=2",
]


def signature_segments(value: str) -> tuple[str, ...]:
    """The runs of 12 or more letters and digits in a sent ``x-signature``, to plant."""
    return tuple(re.findall(r"[A-Za-z0-9]{12,}", value))


def assert_signed(
    request: httpx2.Request, *, api_key: str, verify_key: VerifyKey, now: float
) -> None:
    """Check one request the mock received carries the official API's exact signed headers.

    ``x-api-key`` must be ``api_key``, ``x-timestamp`` the whole seconds of ``now``, and
    ``x-signature`` the standard base64 of an Ed25519 signature that ``verify_key`` verifies
    over the API key, the timestamp, the path and query as received, the method and the
    body bytes as received, joined with no separator.

    Raises:
        AssertionError: A header is missing or differs, or the signature doesn't verify.
    """
    timestamp = str(int(now))
    headers = request.headers
    assert headers.get_list("x-api-key") == [api_key]
    assert headers.get_list("x-timestamp") == [timestamp]
    (signature,) = headers.get_list("x-signature")
    path = request.url.raw_path.decode("ascii")
    message = (api_key + timestamp + path + request.method).encode("utf-8") + request.content
    try:
        verify_key.verify(message, base64.b64decode(signature, validate=True))
    except BadSignatureError:
        msg = f"x-signature doesn't verify over {request.method} {path} and its body"
        raise AssertionError(msg) from None


def quote(name: str, /, **fields: Any) -> dict[str, Any]:
    return {
        "symbol": name,
        "price": 62345.67,
        "bid_inclusive_of_sell_spread": 62200.1,
        "sell_spread": 0.0023,
        "ask_inclusive_of_buy_spread": 62490.25,
        "buy_spread": 0.0023,
        "timestamp": "2031-04-17T12:30:00.123456-04:00",
        **fields,
    }


PAIRS = OFFICIAL_HOST + TRADING_PAIRS_PATH
PAGE_2 = f"{PAIRS}?cursor=synthetic-c2"


def pair(name: str, /, **fields: Any) -> dict[str, Any]:
    """A synthetic v1 pair: decimal strings with trailing zeros kept."""
    asset, _, quote = name.partition("-")
    return {
        "symbol": name,
        "asset_code": asset,
        "quote_code": quote,
        "quote_increment": "0.010000",
        "asset_increment": "0.000000010",
        "min_order_size": "0.000001000",
        "max_order_size": "20.0000000000",
        "status": "tradable",
        **fields,
    }


def page(results: list[Any], next_link: str | None = None) -> dict[str, Any]:
    return {"next": next_link, "previous": None, "results": results}
