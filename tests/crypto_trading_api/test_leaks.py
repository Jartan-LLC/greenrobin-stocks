"""No key or signature in a log record, an exception or a ``repr``, and no account number.

Each case runs on both clients. The signed case plants each signature the client sends:
Ed25519 signs deterministically, so the case computes them beforehand from the fake key,
the fake clock and the sends it scripts, and checks that the sent ones are among them. The
account-number case plants the account number the account read gives and the v2 reads send in
their query. The quoted-reason case plants the keys, an account number, a token and an email
address in the ``detail`` a refusal's message quotes.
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
    CancelAllError,
    Client,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    CryptoApiOrderKeysRefusedError,
    CryptoApiOrderRefusedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.keys import CryptoTradingApiState
from greenrobin_stocks._crypto_trading_api.order_reads import OPEN_ORDERS_PAGE_SIZE
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._crypto_trading_api.signed import signed_request
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    HOLDINGS,
    ORDER_ID,
    ORDERS_URL,
    PLACEMENT_URL,
    SYMBOL,
    account,
    keyed,
    order,
    page,
    serve_account,
    serve_pair,
)
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_SEED,
    PLANTED_PRIVATE_KEY,
    held,
    signature_segments,
)
from tests.harness import HarnessRun, run_routine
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


# Signed requests that succeed, retry, are refused, time out and redirect

PATHS = {
    "success": "/api/v1/crypto/trading/accounts/",
    "retry": "/api/v1/crypto/trading/holdings/",
    "refused": "/api/v1/crypto/trading/orders/",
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
            run_routine(client, signed_request(client._state, "GET", PATHS[name]))
        for name, raised in [
            ("refused", CryptoApiKeysRefusedError),
            ("timeout", RequestTimeoutError),
            ("redirect", RequestRefusedError),
        ]:
            with pytest.raises(raised) as failure:
                run_routine(client, signed_request(client._state, "GET", PATHS[name]))
            inspect_error(check, failure.value)

    sent = {call.request.headers["x-signature"] for call in http.calls}
    assert sent == signatures
    debug = [
        record
        for record in check.records
        if record.name.startswith("greenrobin_stocks.") and record.levelno == logging.DEBUG
    ]
    assert len(debug) == len(http.calls) == 6


# The account number the v2 reads send: in no message, note or log record

PLANTED_ACCOUNT_NUMBER = "planted-account-7k2q"
HOLDINGS_URL = OFFICIAL_HOST + HOLDINGS


def leaks_nothing(check: LeakCheck, error: BaseException) -> None:
    # Not ``vars(error)``: an error's ``body`` holds Robinhood's answer as received, such as a
    # page whose next link carries the number.
    check.inspect(error)
    for note in getattr(error, "__notes__", []):
        check.inspect(note)


def test_the_calls_sending_the_account_number_leak_none(client: Client, http: HttpMock):
    on_planted = {"account_number": PLANTED_ACCOUNT_NUMBER}
    off_host = (
        "https://elsewhere.example.com/api/v2/crypto/trading/orders/"
        f"?account_number={PLANTED_ACCOUNT_NUMBER}&cursor=c2"
    )
    off_host_holdings = (
        "https://elsewhere.example.com/api/v2/crypto/trading/holdings/"
        f"?account_number={PLANTED_ACCOUNT_NUMBER}&cursor=c2"
    )
    for _ in range(8):
        serve_account(http, json=account(account_number=PLANTED_ACCOUNT_NUMBER))
    http.get(ORDERS_URL, query=on_planted, status=500, json={"type": "server_error"})
    open_first = {**on_planted, "limit": str(OPEN_ORDERS_PAGE_SIZE)}
    http.get(ORDERS_URL, query=open_first, body=httpx2.ReadTimeout("synthetic"))
    http.get(ORDERS_URL, query=on_planted, json=page([order()], off_host))
    for _ in range(2):
        http.get(f"{ORDERS_URL}{ORDER_ID}/", query=on_planted, status=404, json={"errors": []})
    http.get(HOLDINGS_URL, query=on_planted, status=400, json={"errors": []})
    http.get(HOLDINGS_URL, query=on_planted, json=page([], off_host_holdings))
    http.get(ORDERS_URL, query=on_planted, json=page([order(), order(id=None)]))
    http.post(f"{ORDERS_URL}{ORDER_ID}/cancel/", status=400, json={"errors": []})
    keyed(client)

    with leak_check(PLANTED_ACCOUNT_NUMBER) as check:
        for call, kind in [
            (client.get_all_crypto_api_orders, RequestRefusedError),
            (client.get_all_open_crypto_api_orders, RequestTimeoutError),
            (client.get_all_crypto_api_orders, UnexpectedResponseError),
            (lambda: client.get_crypto_api_order_info(ORDER_ID), RequestRefusedError),
            (lambda: client.cancel_crypto_api_order(ORDER_ID), RequestRefusedError),
            (client.get_crypto_api_holdings, RequestRefusedError),
            (client.get_crypto_api_holdings, UnexpectedResponseError),
            (client.cancel_all_crypto_api_orders, CancelAllError),
        ]:
            with pytest.raises(kind) as failure:
                call()
            leaks_nothing(check, failure.value)

    assert all(PLANTED_ACCOUNT_NUMBER in str(c.request.url) for c in http.calls[1::2])
    assert len(http.calls) == 17


# A refusal's quoted reason: each planted value in its ``detail`` shows as ``{id}``

PLANTED_TOKEN = "tok-Qx7Lm2Vb9"  # noqa: S105 -- synthetic
# The address's user part is what the check looks for: it holds no ``@`` or ``.``, and finding
# it finds any copy of the whole address.
PLANTED_EMAIL_USER = "planted-owner"
REASON = (
    f"account {PLANTED_ACCOUNT_NUMBER} token {PLANTED_TOKEN} key {FAKE_API_KEY}"
    f" {PLANTED_PRIVATE_KEY} for {PLANTED_EMAIL_USER}@example.com"
)
MASKED_REASON = "account planted-account-{id} token tok-{id} key rh-api-{id} {id} for {id}"
DETAIL = {"detail": REASON}
ERRORS_DETAIL = {"type": "validation_error", "errors": [{"attr": None, "detail": REASON}]}


def test_a_refusal_quoting_robinhoods_reason_leaks_no_planted_value(client: Client, http: HttpMock):
    signed = OFFICIAL_HOST + PATHS["refused"]
    http.get(signed, status=401, json=ERRORS_DETAIL)
    http.get(signed, status=400, json=DETAIL)
    for reply in (DETAIL, ERRORS_DETAIL):
        serve_pair(http)
        http.post(PLACEMENT_URL, status=401, json=reply)
    serve_pair(http)
    http.post(PLACEMENT_URL, status=400, json=ERRORS_DETAIL)
    keyed(client)

    def place() -> object:
        return client.order_crypto_api_limit(SYMBOL, "100", "buy", "0.123400")

    def signed_get() -> object:
        return run_routine(client, signed_request(client._state, "GET", PATHS["refused"]))

    with leak_check(*KEYS, PLANTED_ACCOUNT_NUMBER, PLANTED_TOKEN, PLANTED_EMAIL_USER) as check:
        for call, kind in [
            (signed_get, CryptoApiKeysRefusedError),
            (signed_get, RequestRefusedError),
            (place, CryptoApiOrderKeysRefusedError),
            (place, CryptoApiOrderKeysRefusedError),
            (place, CryptoApiOrderRefusedError),
        ]:
            with pytest.raises(kind) as failure:
                call()
            leaks_nothing(check, failure.value)
            assert f"saying {MASKED_REASON!r}" in str(failure.value)


# The raw methods: their sends, failures and signatures

RAW_GET_PATH = f"/api/v2/crypto/trading/holdings/?account_number={PLANTED_ACCOUNT_NUMBER}"
RAW_POST_PATH = f"/api/v2/crypto/trading/orders/?account_number={PLANTED_ACCOUNT_NUMBER}"
RAW_BODY = {"symbol": "BTC-USD", "side": "buy", "type": "market"}


def raw_inspected(check: LeakCheck, error: BaseException) -> None:
    check.inspect(error)
    for note in getattr(error, "__notes__", []):
        check.inspect(note)


def test_a_raw_get_and_post_and_their_failures_leak_nothing(client: Client, http: HttpMock):
    holdings, orders = OFFICIAL_HOST + HOLDINGS, ORDERS_URL
    http.get(holdings, json={"results": []})
    http.get(holdings, status=401, body="An API credential was not found.")
    http.post(orders, status=201, json={"id": ORDER_ID})
    http.post(orders, status=500, json={"type": "server_error"})
    http.post(orders, body=httpx2.ReadTimeout("synthetic"))
    http.post(orders, status=201, body="<html></html>", headers={"Content-Type": "text/html"})
    keyed(client)
    body = httpx2.Request("POST", OFFICIAL_HOST + RAW_POST_PATH, json=RAW_BODY).content
    signatures = [
        client.sign_crypto_api_request("GET", RAW_GET_PATH)["x-signature"],
        client.sign_crypto_api_request("POST", RAW_POST_PATH, body=body)["x-signature"],
    ]
    planted = [segment for value in signatures for segment in signature_segments(value)]

    with leak_check(*KEYS, PLANTED_ACCOUNT_NUMBER, *planted) as check:
        client.get_crypto_api_raw(RAW_GET_PATH)
        with pytest.raises(CryptoApiKeysRefusedError) as refused:
            client.get_crypto_api_raw(RAW_GET_PATH)
        raw_inspected(check, refused.value)
        client.post_crypto_api_raw(RAW_POST_PATH, json=RAW_BODY)
        for kind in (RequestRefusedError, RequestTimeoutError, UnexpectedResponseError):
            with pytest.raises(kind) as failure:
                client.post_crypto_api_raw(RAW_POST_PATH, json=RAW_BODY)
            raw_inspected(check, failure.value)

    assert {call.request.headers["x-signature"] for call in http.calls} == set(signatures)
    assert all(PLANTED_ACCOUNT_NUMBER in str(call.request.url) for call in http.calls)
    assert len(http.calls) == 6


def test_a_signature_leaves_only_in_signs_return_value(client: Client, http: HttpMock):
    keyed(client)
    refused_calls = [
        lambda: client.sign_crypto_api_request("PATCH", RAW_POST_PATH),
        lambda: client.sign_crypto_api_request(
            "GET", f"/api/../x/?account_number={PLANTED_ACCOUNT_NUMBER}"
        ),
        lambda: client.sign_crypto_api_request(
            "GET", f"/api/..;/x/?account_number={PLANTED_ACCOUNT_NUMBER}"
        ),
        lambda: client.sign_crypto_api_request(RAW_POST_PATH, "POST"),
    ]

    with leak_check(PLANTED_PRIVATE_KEY) as check:
        headers = client.sign_crypto_api_request("POST", RAW_POST_PATH, body=b"{}")
        check.inspect(client)

    planted = [FAKE_API_KEY, *signature_segments(headers["x-signature"])]
    assert headers["x-api-key"] == FAKE_API_KEY
    with leak_check(*KEYS, *planted, PLANTED_ACCOUNT_NUMBER) as check:
        for call in refused_calls:
            with pytest.raises(ValueError) as refused:  # noqa: PT011 -- the leak check is the test
                call()
            check.inspect(refused.value)
        check.inspect(client)
        check.inspect(client._state.get(CryptoTradingApiState))
    assert http.calls == []
