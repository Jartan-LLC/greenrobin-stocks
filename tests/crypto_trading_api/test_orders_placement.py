"""Exact placement requests on both clients.

Each branch (kind, amount form and side) sends exactly two requests: the signed GET of the
pair, then one signed POST to the v1 orders path, whose body is checked byte for byte. Every
price is below $1 on DOGE-USD's six-place price increment.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, CryptoApiOrder
from greenrobin_stocks._crypto_trading_api import order_placement
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    CLIENT_ORDER_ID,
    PAIR_READ_PATH,
    PLACEMENT_PATH,
    PLACEMENT_URL,
    SYMBOL,
    assert_signed_request,
    compact,
    doge_pair,
    fix_client_order_id,
    keyed,
    order,
    page,
    raw_path,
    serve_pair,
)
from tests.crypto_trading_api.support import build_keyed_client, finish
from tests.harness import FakeClock, HarnessRun

pytestmark = pytest.mark.unit

Place = Callable[[Client], CryptoApiOrder]


def market(side: str) -> tuple[Place, str, dict[str, Any]]:
    return (
        lambda c: c.order_crypto_api_market(" doge-usd ", "100", side),
        "market",
        {"asset_quantity": "100"},
    )


def limit(side: str, form: str) -> tuple[Place, str, dict[str, Any]]:
    if form == "quantity":
        return (
            lambda c: c.order_crypto_api_limit(" doge-usd ", "100", side, "0.123400"),
            "limit",
            {"asset_quantity": "100", "limit_price": "0.123400"},
        )
    return (
        lambda c: c.order_crypto_api_limit(
            " doge-usd ", "12.340000", side, "0.123400", amount_in="price"
        ),
        "limit",
        {"quote_amount": "12.340000", "limit_price": "0.123400"},
    )


def stop_loss(side: str, form: str) -> tuple[Place, str, dict[str, Any]]:
    if form == "quantity":
        return (
            lambda c: c.order_crypto_api_stop_loss(
                " doge-usd ", 100, side, "0.120000", time_in_force="gtc"
            ),
            "stop_loss",
            {"asset_quantity": "100", "stop_price": "0.120000", "time_in_force": "gtc"},
        )
    return (
        lambda c: c.order_crypto_api_stop_loss(
            " doge-usd ", "12.340000", side, "0.120000", amount_in="price", time_in_force="GFD"
        ),
        "stop_loss",
        {"quote_amount": "12.340000", "stop_price": "0.120000", "time_in_force": "gfd"},
    )


def stop_limit(side: str, form: str) -> tuple[Place, str, dict[str, Any]]:
    if form == "quantity":
        return (
            lambda c: c.order_crypto_api_stop_limit(
                " doge-usd ", "100", side, "0.123400", "0.120000", time_in_force=" gfw "
            ),
            "stop_limit",
            {
                "asset_quantity": "100",
                "limit_price": "0.123400",
                "stop_price": "0.120000",
                "time_in_force": "gfw",
            },
        )
    return (
        lambda c: c.order_crypto_api_stop_limit(
            " doge-usd ",
            "12.340000",
            side,
            "0.123400",
            "0.120000",
            amount_in="price",
            time_in_force="Gfm\t",
        ),
        "stop_limit",
        {
            "quote_amount": "12.340000",
            "limit_price": "0.123400",
            "stop_price": "0.120000",
            "time_in_force": "gfm",
        },
    )


SIDES = ("buy", "sell")
FORMS = ("quantity", "price")
# Each branch: the side the method is given, the call, the kind and its configuration.
BRANCHES = [pytest.param((side, *market(side)), id=f"market-{side}") for side in SIDES] + [
    pytest.param((side, *build(side, form)), id=f"{build.__name__}-{form}-{side}")
    for build in (limit, stop_loss, stop_limit)
    for form in FORMS
    for side in SIDES
]


# The branches, each exactly the pair GET and one POST


def test_there_are_fourteen_branches():
    assert len(BRANCHES) == 14


@pytest.mark.parametrize("branch", BRANCHES)
def test_each_branch_sends_the_pair_read_then_one_exact_signed_post(
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    branch: tuple[str, Place, str, dict[str, Any]],
):
    side, place, order_type, config = branch
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, json=order(type=order_type, side=side))

    placed = place(keyed(client))

    pair_read, post = (call.request for call in http.calls)
    assert (pair_read.method, raw_path(pair_read), pair_read.content) == (
        "GET",
        PAIR_READ_PATH,
        b"",
    )
    body = {
        "symbol": SYMBOL,
        "client_order_id": CLIENT_ORDER_ID,
        "side": side,
        "type": order_type,
        f"{order_type}_order_config": config,
    }
    assert (post.method, raw_path(post), post.content) == ("POST", PLACEMENT_PATH, compact(body))
    for request in (pair_read, post):
        assert_signed_request(request, harness_run.clock.now())
    assert isinstance(placed, CryptoApiOrder)
    assert placed.client_order_id == CLIENT_ORDER_ID


# A dollar amount goes in quote_amount, and no quantity is computed


DOLLAR_AMOUNTS: list[Place] = [
    lambda c: c.order_crypto_api_limit(SYMBOL, "12.340000", "buy", "0.123400", amount_in="price"),
    lambda c: c.order_crypto_api_stop_loss(
        SYMBOL, "12.340000", "buy", "0.120000", amount_in="price"
    ),
    lambda c: c.order_crypto_api_stop_limit(
        SYMBOL, "12.340000", "buy", "0.123400", "0.120000", amount_in="price"
    ),
]


@pytest.mark.parametrize("place", DOLLAR_AMOUNTS, ids=["limit", "stop_loss", "stop_limit"])
def test_a_dollar_amount_is_sent_as_given_and_no_quantity_is_computed(
    client: Client, http: HttpMock, place: Place
):
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, json=order(client_order_id=None, type=None))

    place(keyed(client))

    body = json.loads(http.calls[-1].request.content)
    (config,) = [value for key, value in body.items() if key.endswith("_order_config")]
    assert config["quote_amount"] == "12.340000"
    assert "asset_quantity" not in config


# A stop order given no time in force is good till cancelled

NO_TIME_IN_FORCE: list[Place] = [
    lambda c: c.order_crypto_api_stop_loss(SYMBOL, "100", "buy", "0.120000"),
    lambda c: c.order_crypto_api_stop_limit(SYMBOL, "100", "buy", "0.123400", "0.120000"),
]


@pytest.mark.parametrize("place", NO_TIME_IN_FORCE, ids=["stop_loss", "stop_limit"])
def test_a_stop_order_given_no_time_in_force_is_sent_good_till_cancelled(
    client: Client, http: HttpMock, place: Place
):
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, json=order(client_order_id=None, type=None))

    place(keyed(client))

    body = json.loads(http.calls[-1].request.content)
    (config,) = [value for key, value in body.items() if key.endswith("_order_config")]
    assert config["time_in_force"] == "gtc"


# Each of the four times in force is sent lower-cased, given in any case and with spaces

STOP_ORDERS: list[Callable[[Client, str], CryptoApiOrder]] = [
    lambda c, tif: c.order_crypto_api_stop_loss(
        SYMBOL, "100", "buy", "0.120000", time_in_force=tif
    ),
    lambda c, tif: c.order_crypto_api_stop_limit(
        SYMBOL, "100", "buy", "0.123400", "0.120000", time_in_force=tif
    ),
]


@pytest.mark.parametrize(
    ("given", "sent"),
    [
        ("gtc", "gtc"),
        ("GTC", "gtc"),
        ("gfd", "gfd"),
        ("GFD", "gfd"),
        ("gfw", "gfw"),
        (" gfw ", "gfw"),
        ("gfm", "gfm"),
        ("Gfm\t", "gfm"),
    ],
)
@pytest.mark.parametrize("place", STOP_ORDERS, ids=["stop_loss", "stop_limit"])
def test_a_stop_order_sends_each_time_in_force_lower_cased(
    client: Client,
    http: HttpMock,
    place: Callable[[Client, str], CryptoApiOrder],
    given: str,
    sent: str,
):
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, json=order(client_order_id=None, type=None))

    place(keyed(client), given)

    body = json.loads(http.calls[-1].request.content)
    (config,) = [value for key, value in body.items() if key.endswith("_order_config")]
    assert config["time_in_force"] == sent


# A client order id the caller gives is sent as given, and none is made

GIVEN_ID = "cccccccc-0000-4000-8000-000000000001"
GIVEN: list[Place] = [
    lambda c: c.order_crypto_api_market(SYMBOL, "100", "buy", client_order_id=GIVEN_ID),
    lambda c: c.order_crypto_api_limit(SYMBOL, "100", "buy", "0.123400", client_order_id=GIVEN_ID),
    lambda c: c.order_crypto_api_stop_loss(
        SYMBOL, "100", "buy", "0.120000", client_order_id=GIVEN_ID
    ),
    lambda c: c.order_crypto_api_stop_limit(
        SYMBOL, "100", "buy", "0.123400", "0.120000", client_order_id=GIVEN_ID
    ),
]


def no_fresh_id() -> str:
    pytest.fail("a fresh client order id was made though the caller gave one")


@pytest.mark.parametrize("place", GIVEN, ids=["market", "limit", "stop_loss", "stop_limit"])
def test_a_given_client_order_id_is_sent_as_given_and_none_is_made(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, place: Place
):
    monkeypatch.setattr(order_placement, "new_client_order_id", no_fresh_id)
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, json=order(client_order_id=GIVEN_ID, type=None))

    placed = place(keyed(client))

    post = http.calls[-1].request
    assert json.loads(post.content)["client_order_id"] == GIVEN_ID
    assert [call.request.method for call in http.calls] == ["GET", "POST"]
    assert placed.client_order_id == GIVEN_ID


# A fresh client order id per placement, echoed on the order returned


def echoing(request: httpx2.Request) -> httpx2.Response:
    if request.method == "GET":
        return httpx2.Response(200, json=page([doge_pair()]))
    sent = json.loads(request.content)
    return httpx2.Response(201, json=order(client_order_id=sent["client_order_id"]))


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_two_placements_carry_two_fresh_uuid4_ids_each_echoed_on_its_order(
    cls: type[Client] | type[AsyncClient],
):
    sent: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST":
            sent.append(json.loads(request.content)["client_order_id"])
        return echoing(request)

    client = build_keyed_client(cls, handler=handler, clock=FakeClock())
    try:
        placed = [
            finish(client.order_crypto_api_limit(SYMBOL, "100", "buy", "0.123400"))
            for _ in range(2)
        ]
    finally:
        finish(client.close())

    assert len(sent) == 2
    assert sent[0] != sent[1]
    for value, order_placed in zip(sent, placed, strict=True):
        assert uuid.UUID(value).version == 4
        assert str(uuid.UUID(value)) == value
        assert isinstance(order_placed, CryptoApiOrder)
        assert order_placed.client_order_id == value
