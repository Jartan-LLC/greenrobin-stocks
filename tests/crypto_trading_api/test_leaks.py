"""No key or signature in a log record, an exception or a ``repr`` (AC-002-7, AC-003-7).

Each case runs on both clients. The signed case plants each signature the client sends:
Ed25519 signs deterministically, so the case computes them beforehand from the fake key,
the fake clock and the sends it scripts, and checks that the sent ones are among them.
"""

import base64
import json
import logging
import re
from pathlib import Path

import httpx2
import pytest
from nacl.signing import SigningKey

from greenrobin_stocks import (
    Client,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    RequestRefusedError,
    RequestTimeoutError,
)
from greenrobin_stocks._crypto_trading_api.keys import CryptoTradingApiState
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST, signed_request
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_SEED,
    PLANTED_PRIVATE_KEY,
    held,
    signature_segments,
)
from tests.harness import HarnessRun
from tests.request.leak_check import LeakCheck, leak_check

pytestmark = pytest.mark.unit

KEYS = (FAKE_API_KEY, PLANTED_PRIVATE_KEY)


def inspect_error(check: LeakCheck, error: BaseException) -> None:
    check.inspect(error)
    check.inspect(vars(error))


def test_giving_saving_loading_and_refusing_keys_leaks_neither_key(
    logged_out_client: Client, harness_run: HarnessRun, tmp_path: Path
):
    unusable = tmp_path / "unusable.json"
    unusable.write_text(
        json.dumps(
            {
                "format": "greenrobin_stocks.crypto_api_keys",
                "version": 1,
                "api_key": FAKE_API_KEY,
                "private_key": PLANTED_PRIVATE_KEY,
            }
        ),
        encoding="utf-8",
    )
    foreign = tmp_path / "foreign.json"
    foreign.write_text(f"{FAKE_API_KEY} {FAKE_PRIVATE_KEY}", encoding="utf-8")

    with leak_check(*KEYS) as check:
        with pytest.raises(CryptoApiKeysMissingError) as missing:
            logged_out_client.save_crypto_api_keys()
        inspect_error(check, missing.value)

        logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
        logged_out_client.save_crypto_api_keys()
        logged_out_client.load_crypto_api_keys()

        for api_key, private_key in [
            (FAKE_API_KEY + " ", FAKE_PRIVATE_KEY),
            (FAKE_API_KEY, PLANTED_PRIVATE_KEY),
            (FAKE_API_KEY, FAKE_PRIVATE_KEY.encode()),
        ]:
            with pytest.raises((TypeError, ValueError)) as refused:
                logged_out_client.set_crypto_api_keys(api_key, private_key)  # pyright: ignore[reportArgumentType]
            inspect_error(check, refused.value)

        for path in (unusable, foreign):
            with pytest.raises(ValueError, match=f"^{re.escape(str(path))} ") as unloaded:
                logged_out_client.load_crypto_api_keys(path=path)
            inspect_error(check, unloaded.value)

        client = harness_run.client
        for obj in (client, client._state, client._state.get(CryptoTradingApiState), held(client)):
            check.inspect(obj)

    assert held(harness_run.client) is not None


def test_no_public_attribute_of_the_client_holds_a_key(
    logged_out_client: Client, harness_run: HarnessRun
):
    logged_out_client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    client = harness_run.client

    with leak_check(*KEYS) as check:
        for name in dir(client):
            if not name.startswith("_"):
                check.inspect(getattr(client, name))
        check.inspect({name: value for name, value in vars(client).items() if name[:1] != "_"})


# AC-003-7: signed requests that succeed, retry, are refused, time out and redirect

PATHS = {
    "success": "/api/v1/crypto/trading/accounts/",
    "retry": "/api/v2/crypto/trading/holdings/",
    "refused": "/api/v2/crypto/trading/orders/",
    "timeout": "/api/v1/crypto/trading/trading_pairs/",
    "redirect": "/api/v1/crypto/marketdata/best_bid_ask/",
}


def expected_signature(path: str, now: float) -> str:
    message = f"{FAKE_API_KEY}{int(now)}{path}GET".encode()
    return base64.b64encode(SigningKey(FAKE_SEED).sign(message).signature).decode("ascii")


def test_signed_requests_leak_no_key_or_signature(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    url = {name: OFFICIAL_HOST + path for name, path in PATHS.items()}
    http.get(url["success"], json={"ok": True})
    http.get(url["retry"], status=429, headers={"Retry-After": "2"})
    http.get(url["retry"], json={"ok": True})
    http.get(url["refused"], status=401, body="An API credential was not found.")
    http.get(url["timeout"], body=httpx2.ReadTimeout("synthetic"))
    http.get(url["redirect"], status=302, headers={"Location": "https://elsewhere.example.com/"})
    start = harness_run.clock.now()
    times = {"success": [start], "retry": [start, start + 2]}
    times |= {name: [start + 2] for name in ("refused", "timeout", "redirect")}
    signatures = {expected_signature(PATHS[n], at) for n, ats in times.items() for at in ats}
    planted = [segment for value in signatures for segment in signature_segments(value)]
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)

    with leak_check(*KEYS, *planted) as check:
        for name in ("success", "retry"):
            client._run(signed_request(client._state, "GET", PATHS[name]))
        for name, raised in [
            ("refused", CryptoApiKeysRefusedError),
            ("timeout", RequestTimeoutError),
            ("redirect", RequestRefusedError),
        ]:
            with pytest.raises(raised) as failure:
                client._run(signed_request(client._state, "GET", PATHS[name]))
            inspect_error(check, failure.value)

    sent = {call.request.headers["x-signature"] for call in http.calls}
    assert sent == signatures
    debug = [
        record
        for record in check.records
        if record.name.startswith("greenrobin_stocks.") and record.levelno == logging.DEBUG
    ]
    assert len(debug) == len(http.calls) == 6
