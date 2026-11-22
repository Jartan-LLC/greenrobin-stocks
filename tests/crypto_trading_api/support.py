"""Plainly fake Crypto Trading API keys, and clients holding them, for the slot's tests.

The official-API tests import it. The API key is ``rh-api-`` and an all-zero UUID, and the
private key is the standard base64 text of a fixed 32-byte seed that spells out it is fake;
neither was ever a Robinhood key. The leak check matches planted values as substrings, so
plant ``FAKE_API_KEY`` and ``PLANTED_PRIVATE_KEY`` (the private key without its ``=``
padding): both are letters, digits and ``-`` only. A sent signature's base64 may hold ``+``
and ``/``, so plant its ``signature_segments``.

``build_keyed_client`` builds a harness client holding the fake keys, and ``assert_signed``
checks one request the mock received against the official API's signing rule.
``changelog_item_naming`` gives the release-pack tests the changelog item they check.
"""

import asyncio
import base64
import contextlib
import inspect
import os
import re
import stat
import sys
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
from tests.harness import FakeClock, Handler, build_client

_T = TypeVar("_T")
_SyncT = TypeVar("_SyncT", bound=Client)
_AsyncT = TypeVar("_AsyncT", bound=AsyncClient)

FAKE_API_KEY = "rh-api-00000000-0000-0000-0000-000000000000"
FAKE_SEED = b"greenrobin-stocks-fake-seed-0001"
FAKE_PRIVATE_KEY = "Z3JlZW5yb2Jpbi1zdG9ja3MtZmFrZS1zZWVkLTAwMDE="
FAKE_VERIFY_KEY: VerifyKey = SigningKey(FAKE_SEED).verify_key
PLANTED_PRIVATE_KEY = FAKE_PRIVATE_KEY.rstrip("=")

# A second fake pair, to replace the first.
OTHER_API_KEY = "rh-api-11111111-1111-1111-1111-111111111111"
OTHER_SEED = b"greenrobin-stocks-fake-seed-0002"
OTHER_PRIVATE_KEY = "Z3JlZW5yb2Jpbi1zdG9ja3MtZmFrZS1zZWVkLTAwMDI="

posix_modes = pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")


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

    Its caller closes its httpx2 client (``client._state.http``), as for ``build_client``.

    Args:
        cls: ``Client``, ``AsyncClient`` or a subclass of either.
        handler: Answers each request, as an ``httpx2.MockTransport`` handler.
        logged_in: Mark the client logged in, with the harness's synthetic login.
        clock: The client's clock; a new ``FakeClock`` by default.

    Returns:
        The new client, holding ``FAKE_API_KEY`` and ``FAKE_PRIVATE_KEY``.
    """
    client = build_client(cls, handler=handler, logged_in=logged_in, clock=clock)
    set_keys(client._state, FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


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


CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"


def changelog_item_naming(name: str) -> str:
    """The one item naming #86 and ``name`` in backticks, its lines joined.

    It is read from the newest changelog section with an item naming #86: ``[Unreleased]``
    until a release moves its entries under ``## [X.Y.Z]`` (``RELEASING.md``), that section
    from then on, whatever later entries ``[Unreleased]`` gains. Only items naming #86 are
    read, so other writers' lines never affect a check.

    Raises:
        ValueError: No section names #86, or it has no such item, or more than one.
    """
    text = CHANGELOG.read_text(encoding="utf-8")
    for section in text.split("\n## [")[1:]:
        # Each top-level list item, its wrapped lines joined.
        items = [
            " ".join(item.split())
            for item in re.split(r"\n(?=- )", section)
            if item.startswith("- ")
        ]
        ours = [item for item in items if "(#86)" in item]
        if ours:
            matches = [item for item in ours if f"`{name}`" in item]
            if len(matches) != 1:
                msg = f"{name}: {len(matches)} #86 CHANGELOG items name it, not 1"
                raise ValueError(msg)
            return matches[0]
    msg = "no CHANGELOG section has an item naming #86"
    raise ValueError(msg)
