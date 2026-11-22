"""The support module's own guarantees, which the other official-API tests rely on."""

import re
from typing import cast

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._crypto_trading_api.keys import build_keys
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST, signed_exchange
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_SEED,
    FAKE_VERIFY_KEY,
    OTHER_API_KEY,
    OTHER_PRIVATE_KEY,
    OTHER_SEED,
    PLANTED_PRIVATE_KEY,
    assert_signed,
    build_keyed_client,
    changelog_item_naming,
    held,
    signature_segments,
)
from tests.harness import FakeClock

pytestmark = pytest.mark.unit

PATH = "/api/v1/crypto/trading/orders/"
PLANTABLE = re.compile(r"[A-Za-z0-9-]+")


def test_the_fake_keys_pass_the_checks_and_match_their_seed_and_verify_key():
    keys = build_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    other = build_keys(OTHER_API_KEY, OTHER_PRIVATE_KEY)

    assert bytes(keys.signing_key) == FAKE_SEED
    assert keys.signing_key.verify_key == FAKE_VERIFY_KEY
    assert bytes(other.signing_key) == OTHER_SEED


@pytest.mark.parametrize("value", [FAKE_API_KEY, PLANTED_PRIVATE_KEY])
def test_the_planted_values_are_letters_digits_and_dashes(value: str):
    assert PLANTABLE.fullmatch(value)
    assert FAKE_PRIVATE_KEY.startswith(PLANTED_PRIVATE_KEY)


def test_signature_segments_are_the_long_alphanumeric_runs():
    assert signature_segments("abcdefghijkl+short/ABCDEFGHIJKLMNOP==") == (
        "abcdefghijkl",
        "ABCDEFGHIJKLMNOP",
    )


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_build_keyed_client_holds_the_fake_keys_on_a_fake_clock(
    cls: type[Client] | type[AsyncClient], http: HttpMock
):
    clock = FakeClock(1_234_567_890.5)

    client = build_keyed_client(cls, handler=http.handle, logged_in=False, clock=clock)

    keys = held(client)
    assert keys is not None
    assert (keys.api_key, keys.private_key) == (FAKE_API_KEY, FAKE_PRIVATE_KEY)
    assert client._state.clock is clock
    assert isinstance(client, cls)
    assert not client._state.logged_in


def signed_send(http: HttpMock) -> httpx2.Request:
    http.post(OFFICIAL_HOST + PATH, status=201, json={"id": "synthetic"})
    client = build_keyed_client(Client, handler=http.handle)
    try:
        client._run(
            signed_exchange(client._state, "POST", PATH, params={"a": "b c"}, json={"n": 1})
        )
    finally:
        cast("httpx2.Client", client._state.http).close()
    (call,) = http.calls
    return call.request


def test_assert_signed_passes_on_a_request_the_signer_signed(http: HttpMock):
    request = signed_send(http)

    assert_signed(request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=1_700_000_000.9)


def changed(request: httpx2.Request, **parts: object) -> httpx2.Request:
    built: dict[str, object] = {
        "method": request.method,
        "url": request.url,
        "headers": request.headers,
        "content": request.content,
    }
    built.update(parts)
    return httpx2.Request(**built)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("change", "now"),
    [
        ({"content": b'{"n": 2}'}, 1_700_000_000.0),
        ({"url": f"{OFFICIAL_HOST}{PATH}?a=b%20d"}, 1_700_000_000.0),
        ({"method": "PATCH"}, 1_700_000_000.0),
        ({}, 1_700_000_001.0),
    ],
    ids=["body", "query", "method", "time"],
)
def test_assert_signed_fails_on_a_changed_byte(
    http: HttpMock, change: dict[str, object], now: float
):
    request = changed(signed_send(http), **change)

    with pytest.raises(AssertionError):
        assert_signed(request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=now)


def test_assert_signed_fails_on_another_key(http: HttpMock):
    request = signed_send(http)
    other = build_keys(OTHER_API_KEY, OTHER_PRIVATE_KEY).signing_key.verify_key

    with pytest.raises(AssertionError):
        assert_signed(request, api_key=OTHER_API_KEY, verify_key=other, now=1_700_000_000.0)
    with pytest.raises(AssertionError, match="x-signature doesn't verify"):
        assert_signed(request, api_key=FAKE_API_KEY, verify_key=other, now=1_700_000_000.0)


def test_the_changelog_lookup_names_an_identifier_no_86_item_holds():
    message = "no_such_method: 0 #86 CHANGELOG items name it, not 1"
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        changelog_item_naming("no_such_method")
