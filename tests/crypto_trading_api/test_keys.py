"""Giving keys to a client (ST-002 AC-002-1 to AC-002-2b, SD-2, SD-3) on both clients."""

import base64
import re

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._crypto_trading_api.keys import (
    CryptoApiKeys,
    CryptoTradingApiState,
    build_keys,
)
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    OTHER_API_KEY,
    OTHER_PRIVATE_KEY,
    OTHER_SEED,
    finish,
    held,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

API_KEY_TYPE = "api_key must be a str: pass the API key as a string, not "
PRIVATE_KEY_TYPE = "private_key must be a str: pass the private key as a string, not "
API_KEY_VALUE = (
    "api_key is not an API key: it must be the key Robinhood shows, "
    "non-empty visible ASCII characters"
)
PRIVATE_KEY_VALUE = (
    "private_key is not a private key: it must be the standard base64 text of a 32-byte "
    "Ed25519 private key"
)

# A seed whose standard base64 holds "+" and "/", so its URL-safe spelling differs.
SLASHED_SEED = bytes([0xFB, 0xEF, 0xFF] * 10 + [0xFB, 0xEF])
SLASHED = base64.b64encode(SLASHED_SEED).decode("ascii")

BAD_API_KEYS = {
    "empty": "",
    "space": "rh-api-has space",
    "tab": "rh-api-has\ttab",
    "newline": FAKE_API_KEY + "\n",
    "delete": "rh-api-\x7f",
    "non-ascii": "rh-api-é",
}
BAD_PRIVATE_KEYS = {
    "empty": "",
    "not-base64": "not base64 at all!",
    "unpadded": FAKE_PRIVATE_KEY.rstrip("="),
    "leading-space": " " + FAKE_PRIVATE_KEY,
    "trailing-newline": FAKE_PRIVATE_KEY + "\n",
    "url-safe": SLASHED.replace("+", "-").replace("/", "_"),
    # The same bytes as the fake key, with a non-zero padding bit: not its canonical text.
    "non-canonical": FAKE_PRIVATE_KEY[:-2] + "F=",
    "non-ascii": "é" * 44,
    # PyNaCl refuses a seed that isn't 32 bytes (AC-002-2b).
    "31-bytes": base64.b64encode(bytes(31)).decode("ascii"),
    "64-bytes": base64.b64encode(bytes(64)).decode("ascii"),
}


def test_a_client_given_keys_returns_none_and_holds_them(
    logged_out_client: Client, harness_run: HarnessRun
):
    assert logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY) is None

    keys = held(harness_run.client)
    assert keys is not None
    assert (keys.api_key, keys.private_key) == (FAKE_API_KEY, FAKE_PRIVATE_KEY)


def test_a_second_client_in_the_process_holds_no_keys(
    logged_out_client: Client, harness_run: HarnessRun
):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    second = type(harness_run.client)()
    try:
        assert held(second) is None
    finally:
        finish(second.close())


def test_setting_again_replaces_the_holder_whole(
    logged_out_client: Client, harness_run: HarnessRun
):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    first = held(harness_run.client)

    logged_out_client.set_crypto_api_keys(OTHER_API_KEY, OTHER_PRIVATE_KEY)

    keys = held(harness_run.client)
    assert keys is not None
    assert keys is not first
    assert (keys.api_key, keys.private_key) == (OTHER_API_KEY, OTHER_PRIVATE_KEY)
    assert bytes(keys.signing_key) == OTHER_SEED


@pytest.mark.parametrize("value", [None, 7, b"rh-api-bytes", ["rh-api"]])
@pytest.mark.parametrize("before", ["none", "held"])
def test_an_api_key_that_isnt_a_str_raises_type_error_and_keeps_the_keys(
    client: Client, harness_run: HarnessRun, value: object, before: str
):
    if before == "held":
        client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    previous = held(harness_run.client)

    with pytest.raises(TypeError) as excinfo:
        client.set_crypto_api_keys(value, OTHER_PRIVATE_KEY)  # pyright: ignore[reportArgumentType]

    assert str(excinfo.value) == API_KEY_TYPE + type(value).__name__
    assert held(harness_run.client) is previous


@pytest.mark.parametrize("value", [None, 7, FAKE_PRIVATE_KEY.encode()])
@pytest.mark.parametrize("before", ["none", "held"])
def test_a_private_key_that_isnt_a_str_raises_type_error_and_keeps_the_keys(
    client: Client, harness_run: HarnessRun, value: object, before: str
):
    if before == "held":
        client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    previous = held(harness_run.client)

    with pytest.raises(TypeError) as excinfo:
        client.set_crypto_api_keys(OTHER_API_KEY, value)  # pyright: ignore[reportArgumentType]

    assert str(excinfo.value) == PRIVATE_KEY_TYPE + type(value).__name__
    assert held(harness_run.client) is previous


@pytest.mark.parametrize("value", BAD_API_KEYS.values(), ids=BAD_API_KEYS.keys())
@pytest.mark.parametrize("before", ["none", "held"])
def test_a_malformed_api_key_raises_value_error_naming_it_and_keeps_the_keys(
    client: Client, harness_run: HarnessRun, value: str, before: str
):
    if before == "held":
        client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    previous = held(harness_run.client)

    with pytest.raises(ValueError, match=f"^{re.escape(API_KEY_VALUE)}$") as excinfo:
        client.set_crypto_api_keys(value, OTHER_PRIVATE_KEY)

    assert held(harness_run.client) is previous
    assert excinfo.value.args == (API_KEY_VALUE,)
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None


@pytest.mark.parametrize("value", BAD_PRIVATE_KEYS.values(), ids=BAD_PRIVATE_KEYS.keys())
@pytest.mark.parametrize("before", ["none", "held"])
def test_a_malformed_private_key_raises_value_error_naming_it_and_keeps_the_keys(
    client: Client, harness_run: HarnessRun, value: str, before: str
):
    if before == "held":
        client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    previous = held(harness_run.client)

    with pytest.raises(ValueError, match=f"^{re.escape(PRIVATE_KEY_VALUE)}$") as excinfo:
        client.set_crypto_api_keys(OTHER_API_KEY, value)

    assert held(harness_run.client) is previous
    assert excinfo.value.args == (PRIVATE_KEY_VALUE,)
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None


def test_the_api_key_type_is_checked_before_the_private_keys_value():
    with pytest.raises(TypeError, match=r"^api_key must be a str"):
        build_keys(7, "")  # pyright: ignore[reportArgumentType]


def test_the_api_key_value_is_checked_before_the_private_keys():
    with pytest.raises(ValueError, match=r"^api_key is not an API key"):
        build_keys("", "")


def test_a_key_of_the_older_form_is_accepted():
    # The record: keys issued before August 13, 2024 keep a form the docs don't describe.
    keys = build_keys("Zm9vYmFyMTIzNDU2Nzg5MA~!", SLASHED)

    assert bytes(keys.signing_key) == SLASHED_SEED


def test_the_holder_and_the_state_show_only_whether_keys_are_held():
    keys = build_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    state = CryptoTradingApiState()

    assert repr(keys) == str(keys) == "CryptoApiKeys(<held>)"
    assert repr(state) == "CryptoTradingApiState(keys not held)"

    state.keys = keys

    assert repr(state) == "CryptoTradingApiState(keys held)"


def test_the_holder_cannot_be_changed():
    keys = build_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    with pytest.raises(AttributeError):
        keys.api_key = OTHER_API_KEY  # pyright: ignore[reportAttributeAccessIssue]
    assert isinstance(keys, CryptoApiKeys)
