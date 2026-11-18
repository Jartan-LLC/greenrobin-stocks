"""Plainly fake Crypto Trading API keys, and clients holding them, for the slot's tests.

The test half of LI-002: the later scopes' tests import it too. The API key is ``rh-api-``
and an all-zero UUID, and the private key is the standard base64 text of a fixed 32-byte
seed that spells out it is fake; neither was ever a Robinhood key. The leak check matches
planted values as substrings, so plant ``FAKE_API_KEY`` and ``PLANTED_PRIVATE_KEY`` (the
private key without its ``=`` padding): both are letters, digits and ``-`` only.
"""

import asyncio
import contextlib
import inspect
import os
import stat
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any, TypeVar

import pytest
from nacl.signing import SigningKey, VerifyKey

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._crypto_trading_api.keys import CryptoApiKeys, CryptoTradingApiState

_T = TypeVar("_T")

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
