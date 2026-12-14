"""A scripted official Crypto Trading API, its URLs and its key file, for the final-gate tests."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks._crypto_trading_api.keyfile import KEY_FILE_FORMAT, KEY_FILE_VERSION
from greenrobin_stocks._crypto_trading_api.order_vocabulary import ORDERS_PATH, PLACEMENT_PATH
from greenrobin_stocks._crypto_trading_api.reads import (
    ACCOUNT_PATH,
    BEST_BID_ASK_PATH,
    TRADING_PAIRS_PATH,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY
from tests.integration.final_gate_offline import (
    FINAL_GATE_CRYPTO_PAIR,
    FINAL_GATE_REASON,
    FinalGateRefusal,
)

STOPS = tuple(f"crypto API stop-loss buy {tif}" for tif in ("gtc", "gfd", "gfw", "gfm"))


KEY_FILE = "robinhood.crypto-api-keys.json"

SYMBOL = f"{FINAL_GATE_CRYPTO_PAIR}-USD"
ACCOUNT_NUMBER = "synthetic-api-account-7q3"
BID, ASK = "60000.02", "60100.02"


SMALLEST = "0.00001"


PAIRS_URL = OFFICIAL_HOST + TRADING_PAIRS_PATH
BID_ASK_URL = OFFICIAL_HOST + BEST_BID_ASK_PATH
ACCOUNT_URL = OFFICIAL_HOST + ACCOUNT_PATH
ORDERS_URL = OFFICIAL_HOST + ORDERS_PATH
PLACEMENT_URL = OFFICIAL_HOST + PLACEMENT_PATH

OTHER_CLIENT_ORDER_ID = "c0ffee00-0000-4000-8000-0000000000ff"
"""A client order id the run never sent, for an answer naming another order."""
Answer = str | FinalGateRefusal | Exception
"""How the stand-in answers an order: ``"ok"``, a refusal, or an error its transport raises."""


@dataclass
class OfficialApi:
    """``trading.robinhood.com`` as the run's writes leave it, each write answered as told.

    Orders are placed on v1's path and listed, read by id and cancelled on v2's, which
    refuses a read whose ``account_number`` isn't the account's. ``duplicate`` answers the
    second order with the first's client order id: ``"refuse"``, ``"new"`` (a second order) or
    ``"first"`` (the first order again). ``cancel_reply`` is ``"string"`` (a JSON string, as
    v2 answers, the default), ``"text"`` (a ``text/plain`` sentence), ``"empty"``, ``"json"``
    (the order) or ``"refuse"`` (a 400, the order left open). ``refused_reads`` refuses the GETs
    of the URLs it holds. ``placed_state`` is the state a placed order is answered in, unless
    ``placed_states`` gives the next orders' states in turn; ``cancel_takes`` says whether a
    cancel leaves the order cancelled, and ``cancel_fill`` the quantity it shows filled; ``bid``
    is the quote's bid. A v2 placement on ``ORDERS_URL`` is refused unless its query names the
    account; else ``raw`` answers it as ``limit`` answers v1's, an order placed in ``raw_state``
    and answered as ``raw_reply`` says: ``"order"``, ``"empty"``, ``"string"``, ``"list"`` (the
    order in a list), ``"no id"`` (the order without its id), ``"slash id"`` and ``"word id"``
    (the order with an id that isn't a UUID), ``"other client id"`` and ``"no client id"`` (the
    order naming another client order id, or none) or ``"html"`` (a 201 in HTML).
    ``account_number`` is the official API account's number, which v2's reads and placement
    must name. ``cookie`` is set on every reply, or on the first ``cookie_replies`` only.
    """

    http: HttpMock
    limit: Answer = "ok"
    duplicate: str = "refuse"
    cancel_reply: str = "string"
    stops: Mapping[str, Answer] = field(default_factory=dict[str, Answer])
    default_time_in_force: str | None = "gtc"
    filters_state: bool = True
    asset_increment: str = SMALLEST
    refused_reads: Mapping[str, FinalGateRefusal] = field(
        default_factory=dict[str, FinalGateRefusal]
    )
    cookie: str | None = None
    cookie_replies: int | None = None
    buying_power: str = "100.00"
    placed_state: str = "open"
    placed_states: list[str] = field(default_factory=list[str])
    cancel_takes: bool = True
    cancel_fill: str | None = None
    bid: str = BID
    raw: Answer = "ok"
    raw_reply: str = "order"
    raw_state: str = "open"
    raw_ids: list[str] = field(default_factory=list[str])
    """The ids of the orders placed on v2, in order."""
    account_number: str = ACCOUNT_NUMBER
    listed: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    """Orders of the owner's the run didn't place, listed before the run's own."""
    orders: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    _handle: Any = None
    _replied: int = 0

    def install(self, monkeypatch: pytest.MonkeyPatch) -> "OfficialApi":
        """Answer the suite mock's requests through the stand-in; call before the setup."""
        self._handle = self.http.handle
        monkeypatch.setattr(self.http, "handle", self.dispatch)
        return self

    @property
    def placed(self) -> list[dict[str, Any]]:
        return list(self.orders.values())

    def dispatch(self, request: httpx2.Request) -> httpx2.Response:
        request.read()
        url = str(request.url).split("?", 1)[0]
        if url.startswith(OFFICIAL_HOST):
            self._answer(request, url)
        return self._handle(request)

    def _reply(
        self, request: httpx2.Request, content_type: str | None = None, **reply: Any
    ) -> None:
        self._replied += 1
        cookied = self.cookie_replies is None or self._replied <= self.cookie_replies
        headers = {"Set-Cookie": self.cookie} if self.cookie and cookied else {}
        if content_type is not None:
            headers["Content-Type"] = content_type
        self.http.add(request.method, str(request.url), headers=headers, **reply)

    def _answer(self, request: httpx2.Request, url: str) -> None:
        method = request.method
        refusal = self.refused_reads.get(url) if method == "GET" else None
        if refusal is not None:
            self._reply(request, json=refusal.body, status=refusal.status)
        elif method == "GET" and url == PAIRS_URL:
            self._reply(request, json=page([pair(self.asset_increment)]))
        elif method == "GET" and url == BID_ASK_URL:
            self._reply(request, json={"results": [bid_ask(self.bid)]})
        elif method == "GET" and url == ACCOUNT_URL:
            self._reply(request, json=account(self.buying_power, self.account_number))
        elif method == "GET" and request.url.params.get("account_number") != self.account_number:
            self._reply(request, json={"detail": FINAL_GATE_REASON}, status=400)
        elif method == "GET" and url == ORDERS_URL:
            self._reply(request, json=page(self._listing(dict(request.url.params))))
        elif method == "GET":
            self._reply(request, json=self.orders[url.removeprefix(ORDERS_URL).strip("/")])
        elif url == PLACEMENT_URL:
            self._place(request, json.loads(request.content))
        elif url == ORDERS_URL:
            self._place_v2(request, json.loads(request.content))
        else:
            self._cancel(request, url.removeprefix(ORDERS_URL).split("/")[0])

    def _listing(self, query: Mapping[str, str]) -> list[dict[str, Any]]:
        everything = [*self.listed, *self.placed]
        state = query.get("state")
        if state is None or not self.filters_state:
            return everything
        return [item for item in everything if item["state"] == state]

    def _place(self, request: httpx2.Request, body: dict[str, Any]) -> None:
        kind = body["type"]
        config = dict(body[f"{kind}_order_config"])
        if kind == "limit":
            reused = [o for o in self.placed if o["client_order_id"] == body["client_order_id"]]
            answer: Answer = self.limit
            if reused and self.duplicate == "first":
                self._reply(request, json=reused[0], status=201)
                return
            if reused and self.duplicate == "refuse":
                answer = FinalGateRefusal(400, {"client_order_id": [FINAL_GATE_REASON]})
            if self.default_time_in_force is not None:
                config["time_in_force"] = self.default_time_in_force
        else:
            answer = self.stops.get(config["time_in_force"], "ok")
        if isinstance(answer, FinalGateRefusal):
            self._reply(request, json=answer.body, status=answer.status)
            return
        if isinstance(answer, Exception):
            self._reply(request, body=answer)
            return
        order_id = f"c0ffee00-0000-4000-8000-{len(self.orders) + 1:012x}"
        placed = {
            "id": order_id,
            "account_number": self.account_number,
            "symbol": body["symbol"],
            "client_order_id": body["client_order_id"],
            "side": body["side"],
            "type": kind,
            "state": self.placed_states.pop(0) if self.placed_states else self.placed_state,
            f"{kind}_order_config": config,
        }
        self.orders[order_id] = placed
        self._reply(request, json=placed, status=201)

    def _place_v2(self, request: httpx2.Request, body: dict[str, Any]) -> None:
        if request.url.params.get("account_number") != self.account_number:
            self._reply(request, json={"detail": FINAL_GATE_REASON}, status=400)
            return
        if isinstance(self.raw, FinalGateRefusal):
            self._reply(request, json=self.raw.body, status=self.raw.status)
            return
        if isinstance(self.raw, Exception):
            self._reply(request, body=self.raw)
            return
        order_id = f"c0ffee00-0000-4000-8000-{len(self.orders) + 1:012x}"
        placed = {
            "id": order_id,
            "account_number": self.account_number,
            "symbol": body["symbol"],
            "client_order_id": body["client_order_id"],
            "side": body["side"],
            "type": body["type"],
            "state": self.raw_state,
            "limit_order_config": dict(body["limit_order_config"]),
        }
        self.orders[order_id] = placed
        self.raw_ids.append(order_id)
        if self.raw_reply == "html":
            self._reply(request, "text/html", body=b"<html>planted</html>", status=201)
            return
        replies: dict[str, Any] = {
            "order": placed,
            "string": "synthetic placement reply",
            "list": [placed],
            "no id": {key: value for key, value in placed.items() if key != "id"},
            "slash id": {**placed, "id": f"{order_id}/x"},
            "word id": {**placed, "id": "synthetic-order"},
            "other client id": {**placed, "client_order_id": OTHER_CLIENT_ORDER_ID},
            "no client id": {
                key: value for key, value in placed.items() if key != "client_order_id"
            },
        }
        if self.raw_reply == "empty":
            self._reply(request, body=b"", status=201)
        else:
            self._reply(request, json=replies[self.raw_reply], status=201)

    def _cancel(self, request: httpx2.Request, order_id: str) -> None:
        if self.cancel_reply == "refuse":
            self._reply(request, json={"detail": FINAL_GATE_REASON}, status=400)
            return
        cancelled = self.orders[order_id]
        if self.cancel_takes:
            cancelled["state"] = "canceled"
        if self.cancel_fill is not None:
            cancelled["filled_asset_quantity"] = self.cancel_fill
        if self.cancel_reply == "text":
            sentence = f"Cancel request has been submitted for order {order_id}"
            self._reply(request, "text/plain", body=sentence)
        elif self.cancel_reply == "empty":
            self._reply(request, "", body=b"")
        elif self.cancel_reply == "string":
            self._reply(request, json="synthetic cancel reply")
        else:
            self._reply(request, json=cancelled)


def page(results: list[dict[str, Any]]) -> dict[str, Any]:
    return {"next": None, "previous": None, "results": results}


def pair(asset_increment: str = SMALLEST) -> dict[str, Any]:
    return {
        "symbol": SYMBOL,
        "asset_code": FINAL_GATE_CRYPTO_PAIR,
        "quote_code": "USD",
        "quote_increment": "0.01",
        "asset_increment": asset_increment,
        "min_order_size": SMALLEST,
        "max_order_size": "100",
        "status": "tradable",
    }


def bid_ask(bid: str = BID) -> dict[str, Any]:
    return {
        "symbol": SYMBOL,
        "price": "60050.02",
        "bid_inclusive_of_sell_spread": bid,
        "sell_spread": "0.001",
        "ask_inclusive_of_buy_spread": ASK,
        "buy_spread": "0.001",
        "timestamp": "2026-11-23T15:00:00Z",
    }


def account(buying_power: str = "100.00", number: str = ACCOUNT_NUMBER) -> dict[str, Any]:
    return {
        "account_number": number,
        "status": "active",
        "buying_power": buying_power,
        "buying_power_currency": "USD",
    }


def write_key_file(directory: Path, content: str | None = None) -> None:
    """Write the made-up keys' file in ``directory``, the run's client's session directory."""
    directory.mkdir(parents=True, exist_ok=True)
    keys = {
        "format": KEY_FILE_FORMAT,
        "version": KEY_FILE_VERSION,
        "api_key": FAKE_API_KEY,
        "private_key": FAKE_PRIVATE_KEY,
    }
    (directory / KEY_FILE).write_text(content or json.dumps(keys), encoding="utf-8")
