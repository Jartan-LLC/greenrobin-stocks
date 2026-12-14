"""The final gate's official Crypto Trading API section, offline, on synthetic keys.

Each run chooses the section alone, on ``final_gate_scenario``'s account reads, with a key file
of the made-up keys in ``tests/crypto_trading_api/support.py`` written where the run's client
looks by default: under ``tmp_path``, never in ``~/.tokens``. ``OfficialApi`` stands in for
``trading.robinhood.com``: it keeps the orders the run placed, answers each write as the test
asks, and records every request on the suite mock. It is installed before the collaborators
are built, so the client's handler goes through it.
"""

import base64
import dataclasses
import json
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.parse import quote_plus

import httpx2
import pytest
from nacl.signing import SigningKey

from greenrobin_stocks import Client, FullLoginRequiredError
from greenrobin_stocks._crypto_trading_api.keyfile import KEY_FILE_FORMAT, KEY_FILE_VERSION
from greenrobin_stocks._crypto_trading_api.keys import CryptoTradingApiState
from greenrobin_stocks._crypto_trading_api.order_vocabulary import ORDERS_PATH, PLACEMENT_PATH
from greenrobin_stocks._crypto_trading_api.reads import (
    ACCOUNT_PATH,
    BEST_BID_ASK_PATH,
    TRADING_PAIRS_PATH,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY, PLANTED_PRIVATE_KEY
from tests.harness import FakeClock, build_client
from tests.integration.final_gate.command import launch
from tests.integration.final_gate.confirmation import CONFIRMATION_DECLINED, PLANNED_PREFIX
from tests.integration.final_gate.crypto_trading_api import restamp_signed
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.output import CANCEL_NOTE
from tests.integration.final_gate.run import EVERY_STEP_SKIPPED, FAILED_EXIT, run
from tests.integration.final_gate.selection import PASSED_TAG, selecting
from tests.integration.final_gate.steps import GateSection
from tests.integration.final_gate_offline import (
    FINAL_GATE_CRYPTO_PAIR,
    FINAL_GATE_REASON,
    FINAL_GATE_SESSION_DIR,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenarioFactory,
    FinalGateSetup,
    non_gets,
)
from tests.integration.live_login import SETUP_MESSAGE
from tests.integration.test_final_gate_selection import ScriptedGit

pytestmark = pytest.mark.unit

LIMIT = "crypto API limit buy"
DUPLICATE = "crypto API duplicate client order id"
STATE_FILTER = "crypto API state filter reads"
CANCEL = "crypto API cancel"
STOPS = tuple(f"crypto API stop-loss buy {tif}" for tif in ("gtc", "gfd", "gfw", "gfm"))
RAW = "crypto API raw v2 limit buy"
COOKIES = "crypto API cookies"
ORDER_STATES = "crypto API order states"
STEPS = (LIMIT, DUPLICATE, STATE_FILTER, CANCEL, *STOPS, RAW, COOKIES, ORDER_STATES)
WRITES = (LIMIT, DUPLICATE, *STOPS, RAW)
"""The steps with an approval screen, in order."""

APPROVE_ALL = f"{APPROVAL_WORD}\n" * len(WRITES)
API_SECTION = frozenset({GateSection.CRYPTO_TRADING_API})
KEY_FILE = "robinhood.crypto-api-keys.json"

SYMBOL = f"{FINAL_GATE_CRYPTO_PAIR}-USD"
ACCOUNT_NUMBER = "synthetic-api-account-7q3"
BID, ASK = "60000.02", "60100.02"
LIMIT_PRICE = "30000.01"
"""Half the bid, floored to the pair's quote increment."""
STOP_PRICE = "90150.03"
"""One and a half times the ask, ceiled to the pair's quote increment."""
SMALLEST = "0.00001"
LIMIT_MOST = "0.3000001"
"""The limit price times the smallest order."""
STOP_MOST = "0.9015003"
"""The stop price times the smallest order, which the buying power must cover."""
PLANNED = [
    f"planned {LIMIT}: price {LIMIT_PRICE}, cash need {LIMIT_MOST}",
    f"planned {DUPLICATE}: price {LIMIT_PRICE}, cash need {LIMIT_MOST}",
    *(f"planned {stop}: price {STOP_PRICE}, cash need {STOP_MOST}" for stop in STOPS),
    f"planned {RAW}: price {LIMIT_PRICE}, cash need {LIMIT_MOST}",
]
"""The section's planned lines, in table order: the duplicate resends the limit buy's order."""
CANCELLED_REPLY = "cancelled, reply application/json, status 200; read back canceled"
RESTED = "rested, cancel confirmed, reply application/json, status 200; time in force answered: {}"
REFUSED = "rejected, CryptoApiOrderRefusedError, status 400"
RAW_RESTED = (
    "rested, cancel confirmed, reply application/json, status 200; time in force answered: gtc"
)
RAW_REFUSED = "rejected, RequestRefusedError, status 400"
COOKIE_VALUE = "planted-cookie-value-x9k"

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


def other_order(state: str, index: int) -> dict[str, Any]:
    return {
        "id": f"0dd00000-0000-4000-8000-{index:012x}",
        "account_number": ACCOUNT_NUMBER,
        "symbol": SYMBOL,
        "client_order_id": f"0dd0c1d0-0000-4000-8000-{index:012x}",
        "side": "buy",
        "type": "limit",
        "state": state,
    }


@pytest.fixture
def api(http: HttpMock, monkeypatch: pytest.MonkeyPatch) -> OfficialApi:
    return OfficialApi(http).install(monkeypatch)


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


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run, and the requests it sent."""

    http: HttpMock

    def official(self) -> list[httpx2.Request]:
        return [
            call.request
            for call in self.http.calls
            if str(call.request.url).startswith(OFFICIAL_HOST)
        ]

    def posted(self) -> list[dict[str, Any]]:
        return [
            json.loads(request.content)
            for request in non_gets(self.http)
            if str(request.url) == PLACEMENT_URL
        ]

    def raw_posted(self) -> list[httpx2.Request]:
        """Each v2 placement the run sent, through the raw POST."""
        return [
            request
            for request in non_gets(self.http)
            if str(request.url).split("?", 1)[0] == ORDERS_URL
        ]

    def cancelled(self) -> list[str]:
        return [
            str(request.url).removeprefix(ORDERS_URL).split("/")[0]
            for request in non_gets(self.http)
            if str(request.url).endswith("/cancel/")
        ]

    def after(self, name: str) -> str:
        outside = self.outside
        return outside[outside.index(f"{name}: {self.outcome(name)}") + 1]


class RunSection(Protocol):
    """Runs the chosen sections, the made-up keys' file in place unless ``keys`` is false."""

    def __call__(
        self,
        typed: str = APPROVE_ALL,
        *,
        keys: bool = True,
        sections: frozenset[GateSection] = API_SECTION,
    ) -> Ran:
        """Run once."""
        ...


@pytest.fixture
def run_section(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
) -> RunSection:
    def make(
        typed: str = APPROVE_ALL,
        *,
        keys: bool = True,
        sections: frozenset[GateSection] = API_SECTION,
    ) -> Ran:
        if keys:
            write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
        scenario = final_gate_scenario()
        setup = final_gate_setup(typed, confirm=APPROVAL_WORD)
        chosen = selecting(sections, "--only")
        arguments = dataclasses.replace(scenario.arguments, selection=chosen)
        code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
        return Ran(setup, code, http)

    return make


def assert_nothing_secret_printed(ran: Ran, api: OfficialApi) -> None:
    planted = [
        FAKE_API_KEY,
        PLANTED_PRIVATE_KEY,
        api.account_number,
        quote_plus(api.account_number),
        COOKIE_VALUE,
        *api.orders,
        *(item["id"] for item in api.listed),
    ]
    assert [secret for secret in planted if secret in ran.setup.stdout.getvalue()] == []


def test_the_section_places_reads_cancels_and_counts_on_the_owners_keys(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    ran = run_section()

    assert ran.outcome(LIMIT) == "resting, time in force answered: gtc"
    assert ran.outcome(DUPLICATE) == REFUSED
    assert ran.after(DUPLICATE) == f"reason: client_order_id: {FINAL_GATE_REASON}"
    assert ran.outcome(STATE_FILTER) == (
        "open: lists it; partially_filled: doesn't list it; orders with its client order id: 1"
    )
    assert ran.outcome(CANCEL) == CANCELLED_REPLY
    for step in STOPS:
        assert ran.outcome(step) == RESTED.format(step.rsplit(" ", 1)[1]), step
    assert ran.outcome(COOKIES) == "none set"
    assert ran.outcome(RAW) == RESTED.format("gtc")
    assert ran.outcome(ORDER_STATES) == "canceled 6; outside the five known: none"
    assert [block[0] for block in ran.screens] == [f"step: {step}" for step in WRITES]
    assert not any(line.startswith(("still open", "failed", "stopped")) for line in ran.outside)
    assert ran.code == 0
    assert_nothing_secret_printed(ran, api)


def test_each_write_is_shown_on_its_screen_far_from_the_market_and_cancelled_once(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    ran = run_section()

    first, duplicate, *stops = ran.posted()
    limit_config = {"asset_quantity": SMALLEST, "limit_price": LIMIT_PRICE}
    assert {key: first[key] for key in ("symbol", "side", "type")} == {
        "symbol": SYMBOL,
        "side": "buy",
        "type": "limit",
    }
    assert first["limit_order_config"] == limit_config
    assert duplicate == first
    assert [stop["stop_loss_order_config"] for stop in stops] == [
        {"asset_quantity": SMALLEST, "stop_price": STOP_PRICE, "time_in_force": tif}
        for tif in ("gtc", "gfd", "gfw", "gfm")
    ]
    assert all(stop["side"] == "buy" for stop in stops)
    # The resting limit buy, then each stop, cancelled once each
    assert ran.cancelled() == list(api.orders)
    v1_screens = [block for block in ran.screens if block[0] != f"step: {RAW}"]
    for block, body in zip(v1_screens, ran.posted(), strict=True):
        assert f"request: POST {PLACEMENT_URL}" in block
        assert json.loads(block[block.index(f"request: POST {PLACEMENT_URL}") + 1][6:]) == body
    assert "most it can cost: 0.3000001" in ran.screens[0]
    assert not any(line.startswith("most it can cost") for line in ran.screens[2])


def test_the_limit_buys_screen_names_the_step_that_cancels_it_and_the_others_cancel_at_once(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    ran = run_section()

    limit, *others = ran.screens
    assert f"it rests until the {CANCEL} step cancels it" in limit
    assert CANCEL_NOTE not in limit
    assert [CANCEL_NOTE in block for block in others] == [True] * len(others)


def test_without_a_key_file_every_step_skips_and_the_section_fails_the_run(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    ran = run_section(keys=False)

    for step in STEPS:
        assert ran.outcome(step) == "skipped, no key file", step
    assert ran.official() == []
    assert ran.screens == []
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}crypto-trading-api: {LIMIT}: ")
    assert ran.code == FAILED_EXIT


def test_a_key_file_the_library_cant_load_skips_by_its_error_kind_alone(
    run_section: RunSection, api: OfficialApi, tmp_path: Path
) -> None:
    write_key_file(
        tmp_path / FINAL_GATE_SESSION_DIR,
        json.dumps({"format": "not ours", "api_key": FAKE_API_KEY}),
    )

    ran = run_section(keys=False)

    for step in STEPS:
        assert ran.outcome(step) == "skipped, key file not loaded, ValueError, no status", step
    assert ran.official() == []
    assert_nothing_secret_printed(ran, api)


def test_an_accepted_duplicate_is_a_second_order_cancelled_at_once(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    api.duplicate = "new"

    ran = run_section()

    assert ran.outcome(DUPLICATE) == f"accepted as a second order; {CANCELLED_REPLY}"
    first, second, *_ = api.orders
    assert ran.cancelled()[:2] == [second, first]
    assert ran.outcome(CANCEL) == CANCELLED_REPLY
    assert not any(line.startswith("still open") for line in ran.outside)
    assert ran.code == 0


def once_the_first_order_rests(api: OfficialApi, change: Callable[[], None]) -> Callable[..., None]:
    """A plant that makes ``change`` before the first request sent after the first order."""
    changed: list[bool] = []

    def plant(_request: httpx2.Request) -> None:
        if api.orders and not changed:
            changed.append(True)
            change()

    return plant


def sent_with_the_first_id(api: OfficialApi) -> int:
    """How many orders were placed with the first order's client order id."""
    first, *_ = api.orders.values()
    return sum(
        order["client_order_id"] == first["client_order_id"] for order in api.orders.values()
    )


def test_a_duplicate_whose_price_is_now_near_the_market_is_skipped_unsent(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the bid falling to one and a half times the first order's price once it rests
    def fall() -> None:
        api.bid = str(Decimal(LIMIT_PRICE) * Decimal("1.5"))

    # a duplicate sent would be a second order
    api.duplicate = "new"
    answer_first(http, api, monkeypatch, once_the_first_order_rests(api, fall))

    ran = run_section()

    assert ran.outcome(DUPLICATE) == "skipped, too near the market"
    assert sent_with_the_first_id(api) == 1


def test_a_duplicate_the_buying_power_no_longer_covers_is_skipped_unsent(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def spend() -> None:
        api.buying_power = "0.00"

    api.duplicate = "new"
    answer_first(http, api, monkeypatch, once_the_first_order_rests(api, spend))

    ran = run_section()

    assert ran.outcome(DUPLICATE) == "skipped, crypto buying power short"
    assert sent_with_the_first_id(api) == 1


def test_a_duplicate_answered_with_the_first_order_places_nothing_more(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    api.duplicate = "first"

    ran = run_section()

    assert ran.outcome(DUPLICATE) == "accepted, answered with the first order"
    assert ran.outcome(CANCEL) == CANCELLED_REPLY
    # One order per write but the duplicate
    assert len(api.orders) == len(WRITES) - 1
    assert not any(line.startswith("still open") for line in ran.outside)


@pytest.mark.parametrize(
    ("reply", "shape"),
    [
        pytest.param("empty", "none, status 200", id="no-body"),
        pytest.param(
            "json",
            "JSON, keys id, account_number, symbol, client_order_id, side, type, state, "
            "limit_order_config, status 200",
            id="the-order",
        ),
        pytest.param("string", "application/json, status 200", id="json-string"),
    ],
)
def test_the_cancel_records_the_replys_shape_never_its_values(
    run_section: RunSection,
    api: OfficialApi,
    reply: str,
    shape: str,
) -> None:
    api.cancel_reply = reply

    ran = run_section()

    assert ran.outcome(CANCEL) == f"cancelled, reply {shape}; read back canceled"
    assert_nothing_secret_printed(ran, api)


def test_the_default_time_in_force_reads_none_when_the_answer_gives_none(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    api.default_time_in_force = None

    ran = run_section()

    assert ran.outcome(LIMIT) == "resting, time in force answered: none"


def test_a_state_filter_robinhood_ignores_shows_as_listing_the_resting_order(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    api.filters_state = False

    ran = run_section()

    assert ran.outcome(STATE_FILTER) == (
        "open: lists it; partially_filled: lists it; orders with its client order id: 1"
    )
    sent = [
        request.url.params.get("state")
        for request in ran.official()
        if request.method == "GET" and str(request.url).startswith(ORDERS_URL + "?")
    ]
    assert sent[:2] == ["open", "partially_filled"]


def test_a_refused_time_in_force_is_its_answer_and_the_other_stops_still_run(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    api.stops = {"gfw": FinalGateRefusal(400, {"time_in_force": [FINAL_GATE_REASON]})}

    ran = run_section()

    gtc, gfd, gfw, gfm = STOPS
    assert ran.outcome(gfw) == REFUSED
    assert ran.after(gfw) == f"reason: time_in_force: {FINAL_GATE_REASON}"
    for step in (gtc, gfd, gfm):
        assert ran.outcome(step) == RESTED.format(step.rsplit(" ", 1)[1]), step
    assert not any(line.startswith("still open") for line in ran.outside)
    assert ran.code == 0


def test_a_declined_stop_sends_nothing_and_the_others_still_run(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    typed = f"{APPROVAL_WORD}\n" * 2 + "no\n" + f"{APPROVAL_WORD}\n" * 4

    ran = run_section(typed)

    assert ran.outcome(STOPS[0]) == "declined"
    sent = [body["stop_loss_order_config"]["time_in_force"] for body in ran.posted()[2:]]
    assert sent == ["gfd", "gfw", "gfm"]
    assert ran.code == 0


API_CHANGE = "src/greenrobin_stocks/_crypto_trading_api/orders.py"
DECLINE_FIRST_STOP = f"{APPROVAL_WORD}\n" * 2 + "no\n" + f"{APPROVAL_WORD}\n" * 4


def launch_on_an_api_change(setup: FinalGateSetup, http: HttpMock, git: ScriptedGit) -> Ran:
    """Launch the tool as the owner does, on a change that chooses the section alone."""
    code = launch(
        ["--crypto-pair", FINAL_GATE_CRYPTO_PAIR],
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        login=lambda client: None,
        git=git,
    )
    return Ran(setup, code, http)


@pytest.mark.parametrize(
    ("typed", "tag_line"),
    [
        pytest.param(
            APPROVE_ALL, f"{PASSED_TAG} moved to {ScriptedGit.HEAD[:12]}", id="every-step"
        ),
        pytest.param(
            DECLINE_FIRST_STOP, f"{PASSED_TAG} not moved: not run: {STOPS[0]}", id="declined-stop"
        ),
    ],
)
def test_a_pass_moves_the_tag_only_when_every_step_of_the_section_ran(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    api: OfficialApi,
    tmp_path: Path,
    typed: str,
    tag_line: str,
) -> None:
    write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
    final_gate_scenario()
    git = ScriptedGit(API_CHANGE)

    ran = launch_on_an_api_change(final_gate_setup(typed, confirm=APPROVAL_WORD), http, git)

    assert ran.code == 0
    assert ran.outside[-1] == tag_line
    tagged = ("tag", "--force", PASSED_TAG, ScriptedGit.HEAD) in git.calls
    assert tagged is (typed == APPROVE_ALL)


@pytest.mark.parametrize(
    ("planted", "kind", "unsent", "not_run"),
    [
        pytest.param(
            {"stops": {"gtc": httpx2.ConnectError("planted")}},
            "CryptoApiOrderConnectionFailedError",
            (STOPS[0],),
            (STOPS[0],),
            id="approved-send-never-connected",
        ),
        pytest.param(
            # The library checks the quantity against the pair's increment and raises before
            # any approval screen, for each order.
            {"asset_increment": "0.00002"},
            "ValueError",
            (LIMIT, *STOPS),
            (LIMIT, DUPLICATE, STATE_FILTER, CANCEL, *STOPS),
            id="library-check-before-approval",
        ),
    ],
)
def test_a_pass_with_an_order_that_sent_nothing_keeps_the_tag(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    api: OfficialApi,
    tmp_path: Path,
    planted: Mapping[str, Any],
    kind: str,
    unsent: tuple[str, ...],
    not_run: tuple[str, ...],
) -> None:
    # GIVEN an order step whose order sent nothing, and every other step answered
    for name, value in planted.items():
        setattr(api, name, value)
    write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
    final_gate_scenario()
    git = ScriptedGit(API_CHANGE)

    ran = launch_on_an_api_change(final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD), http, git)

    assert ran.outside[-1] == f"{PASSED_TAG} not moved: not run: {', '.join(not_run)}"
    assert not any(call[0] == "tag" for call in git.calls)
    assert ran.code == 0
    for step in unsent:
        assert ran.outcome(step) == f"skipped, order not sent, {kind}, no status", step
    assert not any(line.startswith("still open") for line in ran.outside)


def test_a_run_without_a_key_file_fails_and_keeps_the_tag(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    api: OfficialApi,
) -> None:
    final_gate_scenario()
    git = ScriptedGit(API_CHANGE)

    ran = launch_on_an_api_change(final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD), http, git)

    # Skipped steps sent nothing, so the section fails the run and no pass is recorded.
    assert ran.outside[-1].startswith(
        f"{EVERY_STEP_SKIPPED}crypto-trading-api: {LIMIT}: skipped, no key file; "
    )
    assert ran.code == FAILED_EXIT
    assert not any(call[0] == "tag" for call in git.calls)


@pytest.mark.parametrize(
    ("url", "read"),
    [
        pytest.param(PAIRS_URL, "crypto API pair", id="pair"),
        pytest.param(BID_ASK_URL, "crypto API quote", id="quote"),
        pytest.param(ACCOUNT_URL, "crypto API account", id="account"),
    ],
)
def test_a_read_an_order_needs_that_fails_skips_its_order_as_not_read(
    run_section: RunSection,
    api: OfficialApi,
    url: str,
    read: str,
) -> None:
    api.refused_reads = {url: FinalGateRefusal(500, {"detail": "planted"})}

    ran = run_section()

    for step in (LIMIT, *STOPS, RAW):
        assert ran.outcome(step) == f"skipped, {read} not read, RequestRefusedError, status 500"
    assert ran.posted() == []
    assert ran.raw_posted() == []
    assert ran.screens == []


def test_a_declined_limit_buy_skips_the_steps_on_its_order_and_still_runs_the_rest(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    typed = "no\n" + f"{APPROVAL_WORD}\n" * (len(STOPS) + 1)

    ran = run_section(typed)

    assert ran.outcome(LIMIT) == "declined"
    for step in (DUPLICATE, STATE_FILTER, CANCEL):
        assert ran.outcome(step) == "skipped, no order resting", step
    for step in STOPS:
        assert ran.outcome(step) == RESTED.format(step.rsplit(" ", 1)[1]), step
    assert ran.outcome(ORDER_STATES) == "canceled 5; outside the five known: none"
    assert [body["type"] for body in ran.posted()] == ["stop_loss"] * len(STOPS)


def test_a_limit_buy_that_may_have_been_placed_stops_the_run_and_stays_listed_open(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    # GIVEN a 500 to the order's POST, which may come after Robinhood took the order
    api.limit = FinalGateRefusal(500, {"detail": "planted"})

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {LIMIT}: may have been placed, CryptoApiOrderRefusedError, status 500",
        f"still open: {LIMIT}",
    ]
    assert len(ran.posted()) == 1
    assert ran.code == FAILED_EXIT


def test_a_refused_limit_buy_is_its_answer_and_leaves_nothing_open(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    api.limit = FinalGateRefusal(400, {"limit_order_config": [FINAL_GATE_REASON]})

    ran = run_section()

    assert ran.outcome(LIMIT) == REFUSED
    assert ran.after(LIMIT) == f"reason: limit_order_config: {FINAL_GATE_REASON}"
    assert ran.outcome(CANCEL) == "skipped, no order resting"
    assert not any(line.startswith("still open") for line in ran.outside)


@pytest.mark.parametrize(
    ("cookie", "outcome"),
    [
        pytest.param(
            f"__cf_bm={COOKIE_VALUE}; Domain=.robinhood.com; Path=/",
            "set: .robinhood.com __cf_bm; reaches api.robinhood.com: yes",
            id="robinhood-wide",
        ),
        pytest.param(
            f"rh_trading={COOKIE_VALUE}; Path=/",
            "set: trading.robinhood.com rh_trading; reaches api.robinhood.com: no",
            id="host-only",
        ),
    ],
)
def test_the_cookie_check_names_each_cookie_set_by_domain_and_name_never_its_value(
    run_section: RunSection,
    api: OfficialApi,
    cookie: str,
    outcome: str,
) -> None:
    api.cookie = cookie

    ran = run_section()

    assert ran.outcome(COOKIES) == outcome
    assert_nothing_secret_printed(ran, api)


def test_the_order_count_names_each_state_word_and_those_outside_the_five(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    api.listed = [other_order("filled", 1), other_order("rejected", 2), other_order("filled", 3)]

    ran = run_section()

    assert ran.outcome(ORDER_STATES) == (
        "canceled 6, filled 2, rejected 1; outside the five known: rejected"
    )
    assert_nothing_secret_printed(ran, api)


def test_the_section_runs_only_when_chosen_and_its_pair_is_on_the_confirmation_screen(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    other = run_section("", sections=frozenset({GateSection.CRYPTO}))
    assert not any(line.startswith(STEPS) for line in other.outside)
    assert other.official() == []

    chosen = run_section()
    assert any(
        line.startswith(f"crypto pair: {FINAL_GATE_CRYPTO_PAIR} ") for line in chosen.confirmation
    )


def test_a_cancel_that_fails_stops_at_the_cancel_with_the_limit_buy_still_open(
    run_section: RunSection, api: OfficialApi
) -> None:
    api.cancel_reply = "refuse"

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: cancel RequestRefusedError, status 400",
        f"still open: {LIMIT}",
    ]
    assert [order["state"] for order in api.placed] == ["open"]
    assert ran.code == FAILED_EXIT


def order_posts(http: HttpMock) -> list[httpx2.Request]:
    """Every order POST the run sent to the official API, cancels left out."""
    return [
        request
        for request in non_gets(http)
        if str(request.url).startswith(OFFICIAL_HOST) and not request.url.path.endswith("/cancel/")
    ]


def verifies(request: httpx2.Request) -> bool:
    """Whether the request's signature is the made-up key's over what the request carries."""
    message = (
        FAKE_API_KEY
        + request.headers["x-timestamp"]
        + request.url.raw_path.decode("ascii")
        + request.method
    ).encode("utf-8") + request.content
    verify_key = SigningKey(base64.b64decode(FAKE_PRIVATE_KEY)).verify_key
    try:
        verify_key.verify(message, base64.b64decode(request.headers["x-signature"]))
    except Exception:
        return False
    return True


KeyedClient = Callable[[FakeClock], Client]
"""Builds a client holding the made-up keys, on the clock given."""


@pytest.fixture
def keyed_client(http: HttpMock) -> Iterator[KeyedClient]:
    built: list[Client] = []

    def make(clock: FakeClock) -> Client:
        client = build_client(Client, handler=http.handle, clock=clock)
        client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
        built.append(client)
        return client

    yield make
    for client in built:
        cast("httpx2.Client", client._state.http).close()


def signed_request(client: Client) -> tuple[httpx2.Request, dict[str, str]]:
    """An order POST signed through the client's public signing method, and the headers it gave."""
    request = httpx2.Request("POST", ORDERS_URL, json={"symbol": SYMBOL, "side": "buy"})
    headers = client.sign_crypto_api_request(
        request.method, request.url.raw_path.decode("ascii"), body=request.content
    )
    request.headers.update(headers)
    return request, headers


SIGNED = ("x-api-key", "x-timestamp", "x-signature")
"""The headers the library's signer sets."""


# The restamp signs through the library's public signing method, so a change to what that
# method signs, or to what the library builds, fails here.
@pytest.mark.usefixtures("api")
def test_with_the_clock_unmoved_a_restamp_signs_through_the_public_method_what_the_library_built(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN every order POST recorded as the library built it, when it reaches the gate
    write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    built: list[tuple[str, str, bytes, dict[str, str]]] = []
    check = setup.gate.check

    def recording(request: httpx2.Request) -> None:
        request.read()
        official = request.method == "POST" and str(request.url).startswith(OFFICIAL_HOST)
        if official and not request.url.path.endswith("/cancel/"):
            path = request.url.raw_path.decode("ascii")
            signed = {name: request.headers[name] for name in SIGNED}
            built.append((request.method, path, request.content, signed))
        check(request)

    monkeypatch.setattr(setup.gate, "check", recording)
    # AND every method, path and body the restamp hands the client's public signing method
    inputs: list[tuple[str, str, bytes | str]] = []
    sign = setup.client.sign_crypto_api_request

    def spying(method: str, path: str, *, body: bytes | str = b"") -> dict[str, str]:
        inputs.append((method, path, body))
        return sign(method, path, body=body)

    monkeypatch.setattr(setup.client, "sign_crypto_api_request", spying)
    arguments = dataclasses.replace(scenario.arguments, selection=selecting(API_SECTION, "--only"))

    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    # THEN the restamp signed what the library built, and what went out is that, byte for byte
    sent = order_posts(http)
    assert len(built) == len(inputs) == len(sent) > 0
    for (method, path, body, headers), signing, request in zip(built, inputs, sent, strict=True):
        assert signing == (method, path, body)
        assert (request.method, request.url.raw_path.decode("ascii"), request.content) == (
            method,
            path,
            body,
        )
        assert {name: request.headers[name] for name in SIGNED} == headers
    assert code == 0


def test_a_restamp_later_carries_the_later_time_and_a_signature_that_verifies(
    keyed_client: KeyedClient,
) -> None:
    clock = FakeClock(1_700_000_000.0)
    client = keyed_client(clock)
    request, signed = signed_request(client)
    clock.sleep(60)

    restamp_signed(request, client)

    assert request.headers["x-timestamp"] == "1700000060"
    assert request.headers["x-api-key"] == signed["x-api-key"]
    assert request.headers["x-signature"] != signed["x-signature"]
    assert verifies(request)


@pytest.mark.parametrize(
    "request_",
    [
        pytest.param(httpx2.Request("POST", ORDERS_URL, json={}), id="unsigned"),
        # A path the signing method takes, so only the host keeps it unsigned
        pytest.param(
            httpx2.Request(
                "POST", f"https://api.robinhood.com{PLACEMENT_PATH}", headers={"x-signature": "a"}
            ),
            id="another-host",
        ),
    ],
)
def test_a_restamp_leaves_a_request_it_didnt_sign_unchanged(
    keyed_client: KeyedClient, request_: httpx2.Request
) -> None:
    before = dict(request_.headers)

    restamp_signed(request_, keyed_client(FakeClock()))

    assert dict(request_.headers) == before


@pytest.mark.usefixtures("api")
def test_each_order_carries_the_time_it_was_approved_and_a_signature_that_verifies(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the owner taking a minute over each approval screen
    write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    ask = setup.gate.ask
    approved_at: list[float] = []

    def slow_ask(lines: Sequence[str]) -> bool:
        setup.clock.sleep(60)
        answer = ask(lines)
        approved_at.append(setup.clock.now())
        return answer

    monkeypatch.setattr(setup.gate, "ask", slow_ask)
    arguments = dataclasses.replace(scenario.arguments, selection=selecting(API_SECTION, "--only"))

    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    # THEN every order went out stamped with its approval's time, its signature verifying,
    # and the confirmation's approval is the first of those times, not an order's
    sent = order_posts(http)
    assert [request.headers["x-timestamp"] for request in sent] == [
        str(int(moment)) for moment in approved_at[1:]
    ]
    assert all(verifies(request) for request in sent)
    assert any(str(request.url).split("?", 1)[0] == ORDERS_URL for request in sent)
    assert code == 0


@pytest.mark.usefixtures("api")
def test_a_restamp_that_fails_sends_nothing_and_lists_nothing_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the client's keys gone while the limit buy's screen waits for its answer
    write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    ask = setup.gate.ask

    def keys_gone(lines: Sequence[str]) -> bool:
        if f"step: {LIMIT}" in lines:
            setup.client._state.get(CryptoTradingApiState).keys = None
        return ask(lines)

    monkeypatch.setattr(setup.gate, "ask", keys_gone)
    arguments = dataclasses.replace(scenario.arguments, selection=selecting(API_SECTION, "--only"))

    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = Ran(setup, code, http)
    assert ran.outcome(LIMIT) == "skipped, order not sent, CryptoApiKeysMissingError, no status"
    assert order_posts(http) == []
    assert not any(line.startswith("still open") for line in ran.outside)


# The cancel's reads: the gate's own read of the order before the cancel, then the library's


def answer_first(
    http: HttpMock,
    api: OfficialApi,
    monkeypatch: pytest.MonkeyPatch,
    plant: Callable[[httpx2.Request], FinalGateRefusal | None],
) -> None:
    """Answer a request ``plant`` gives a refusal for with it, every other through ``api``."""

    def handle(request: httpx2.Request) -> httpx2.Response:
        request.read()
        refusal = plant(request)
        if refusal is None:
            return api.dispatch(request)
        http.add(request.method, str(request.url), json=refusal.body, status=refusal.status)
        return api._handle(request)

    monkeypatch.setattr(http, "handle", handle)


def by_id(request: httpx2.Request) -> bool:
    """Whether ``request`` reads one order by its id."""
    url = str(request.url).split("?", 1)[0]
    return request.method == "GET" and url.startswith(ORDERS_URL) and url != ORDERS_URL


@pytest.mark.parametrize(
    ("state", "left"),
    [
        pytest.param("pending", [f"still open: {LIMIT}"], id="pending"),
        # A fill is bought crypto to sell back, as the run sheet says
        pytest.param("filled", [f"round trip unfinished: {LIMIT}"], id="filled"),
        pytest.param(
            "partially_filled",
            [f"still open: {LIMIT}", f"round trip unfinished: {LIMIT}"],
            id="partially-filled",
        ),
        # Robinhood ended it: nothing is left open
        pytest.param("canceled", [], id="canceled"),
        pytest.param("failed", [], id="failed"),
    ],
)
def test_an_order_answered_in_a_state_other_than_open_stops_listing_what_it_leaves(
    run_section: RunSection, api: OfficialApi, state: str, left: list[str]
) -> None:
    api.placed_state = state

    ran = run_section()

    assert ran.outside[-1 - len(left) :] == [f"stopped at {LIMIT}: {state} when placed", *left]
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(
    ("duplicate", "step", "left"),
    [
        pytest.param("new", DUPLICATE, f"{LIMIT}, {DUPLICATE}", id="the-duplicates-second-order"),
        pytest.param("refuse", STOPS[0], STOPS[0], id="a-stop-loss-buy"),
    ],
)
def test_each_order_answered_in_a_state_other_than_open_stops_with_it_still_open(
    run_section: RunSection, api: OfficialApi, duplicate: str, step: str, left: str
) -> None:
    # GIVEN the limit buy answered open and the next order placed answered pending
    api.placed_states = ["open", "pending"]
    api.duplicate = duplicate

    ran = run_section()

    assert ran.outside[-2:] == [f"stopped at {step}: pending when placed", f"still open: {left}"]
    assert ran.code == FAILED_EXIT


def test_a_cancelled_order_that_part_filled_stops_as_a_round_trip_unfinished(
    run_section: RunSection, api: OfficialApi
) -> None:
    # GIVEN the resting limit buy reading cancelled after its cancel, with a quantity filled
    api.cancel_fill = "0.00000001"

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: canceled after a partial fill",
        f"round trip unfinished: {LIMIT}",
    ]
    assert ran.code == FAILED_EXIT


def test_a_cancelled_order_with_nothing_filled_is_cancelled_cleanly(
    run_section: RunSection, api: OfficialApi
) -> None:
    api.cancel_fill = "0"

    ran = run_section()

    assert ran.outcome(CANCEL) == CANCELLED_REPLY
    assert ran.code == 0


def test_a_cancel_the_order_never_shows_stops_when_its_wait_ends_with_the_order_open(
    run_section: RunSection, api: OfficialApi
) -> None:
    api.cancel_takes = False

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: open when its wait ended",
        f"still open: {LIMIT}",
    ]
    # A read every POLL_SECONDS through its wait, _CANCEL_WAIT_SECONDS, then the stop
    official = ran.official()
    cancel = next(
        at for at, request in enumerate(official) if request.url.path.endswith("/cancel/")
    )
    assert sum(by_id(request) for request in official[cancel:]) == 60 // 2 + 1
    assert ran.code == FAILED_EXIT


def test_an_order_found_pending_before_its_cancel_stops_with_the_limit_buy_still_open(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the resting limit buy reading `pending` once the cancel step reads it by id
    def pending(request: httpx2.Request) -> None:
        if by_id(request):
            for order in api.placed:
                order["state"] = "pending"

    answer_first(http, api, monkeypatch, pending)

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: pending before its cancel",
        f"still open: {LIMIT}",
    ]
    assert ran.cancelled() == []
    assert ran.code == FAILED_EXIT


def test_an_order_found_filled_after_its_cancel_stops_at_the_cancel(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the limit buy reading `filled` at every read by id after its cancel was sent
    cancels: list[str] = []

    def filled_after_cancel(request: httpx2.Request) -> None:
        if request.method == "POST" and "cancel" in str(request.url):
            cancels.append(str(request.url))
        elif cancels and by_id(request):
            for order in api.placed:
                order["state"] = "filled"

    answer_first(http, api, monkeypatch, filled_after_cancel)

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: filled after its cancel",
        f"round trip unfinished: {LIMIT}",
    ]
    assert ran.code == FAILED_EXIT


def test_an_order_found_filled_before_its_cancel_stops_as_a_round_trip_unfinished(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the resting limit buy reading `filled` once the cancel step reads it by id
    def filled(request: httpx2.Request) -> None:
        if by_id(request):
            for order in api.placed:
                order["state"] = "filled"

    answer_first(http, api, monkeypatch, filled)

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: filled before its cancel",
        f"round trip unfinished: {LIMIT}",
    ]
    assert ran.cancelled() == []


def ended_when_read(api: OfficialApi, state: str, filled: str) -> Callable[[httpx2.Request], None]:
    """A plant for :func:`answer_first`: each read by id finds the orders ``state``, ``filled``."""

    def plant(request: httpx2.Request) -> None:
        if by_id(request):
            for order in api.placed:
                order["state"] = state
                order["filled_asset_quantity"] = filled

    return plant


@pytest.mark.parametrize("state", ["canceled", "failed"])
def test_an_order_robinhood_ended_before_its_cancel_stops_with_nothing_left_open(
    run_section: RunSection,
    api: OfficialApi,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    state: str,
) -> None:
    # GIVEN the resting limit buy reading ended, nothing filled, once the cancel step reads it
    answer_first(http, api, monkeypatch, ended_when_read(api, state, "0"))

    ran = run_section()

    assert ran.outside[-1] == f"stopped at {CANCEL}: {state} before its cancel"
    assert ran.cancelled() == []
    assert ran.code == FAILED_EXIT


def test_an_order_robinhood_cancelled_after_a_part_fill_stops_as_a_round_trip_unfinished(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the resting limit buy reading cancelled with a quantity filled once the cancel step
    # reads it: what filled was bought, to sell back
    answer_first(http, api, monkeypatch, ended_when_read(api, "canceled", "0.00000001"))

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: canceled before its cancel",
        f"round trip unfinished: {LIMIT}",
    ]
    assert ran.cancelled() == []
    assert ran.code == FAILED_EXIT


@pytest.mark.usefixtures("api")
def test_no_request_asks_for_orders_in_the_pending_state(run_section: RunSection) -> None:
    ran = run_section()

    assert [r.url for r in ran.official() if r.url.params.get("state") == "pending"] == []
    assert ran.code == 0


def test_a_404_at_the_orders_read_before_its_cancel_stops_with_the_limit_buy_still_open(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN every read of the order by its id answered 404: the gate's read before the cancel
    # sees it first
    answer_first(
        http,
        api,
        monkeypatch,
        lambda request: FinalGateRefusal(404, {"detail": "Not found."}) if by_id(request) else None,
    )

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: RequestRefusedError, status 404",
        f"still open: {LIMIT}",
    ]
    assert ran.cancelled() == []
    assert ran.code == FAILED_EXIT


def test_a_failed_account_read_in_the_cancel_itself_stops_at_the_cancel_with_the_limit_buy_open(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the account read after the gate's read of the order by id, the library cancel's
    # own read, answered 500
    read_by_id: list[httpx2.Request] = []

    def failed_account_read(request: httpx2.Request) -> FinalGateRefusal | None:
        if by_id(request):
            read_by_id.append(request)
        elif read_by_id and str(request.url).split("?", 1)[0] == ACCOUNT_URL:
            return FinalGateRefusal(500, {"detail": FINAL_GATE_REASON})
        return None

    answer_first(http, api, monkeypatch, failed_account_read)

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {CANCEL}: cancel RequestRefusedError, status 500",
        f"still open: {LIMIT}",
    ]
    assert ran.cancelled() == []
    assert ran.code == FAILED_EXIT


# The raw v2 limit buy: placed and cancelled through post_crypto_api_raw


def raw_id(api: OfficialApi) -> str:
    """The id of the one order the raw v2 limit buy placed."""
    (order_id,) = api.raw_ids
    return order_id


def raw_cancels(ran: Ran, api: OfficialApi) -> list[httpx2.Request]:
    """Each cancel sent for the raw v2 limit buy's order."""
    return [
        request
        for request in non_gets(ran.http)
        if any(request.url.path.endswith(f"/{order_id}/cancel/") for order_id in api.raw_ids)
    ]


def named(ran: Ran) -> str:
    """How each stop line of the raw v2 limit buy ends: with the client order id it sent."""
    (placement,) = ran.raw_posted()
    return f", client order id {json.loads(placement.content)['client_order_id']}"


def test_the_raw_v2_limit_buy_rests_far_below_the_market_and_is_cancelled_through_the_raw_post(
    run_section: RunSection, api: OfficialApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the cancel answered with a JSON string, as v2 answers, and every raw POST recorded
    api.cancel_reply = "string"
    raw_paths: list[str] = []
    post_raw = Client.post_crypto_api_raw

    def recording(client: Client, path: str, **kwargs: Any) -> object:
        raw_paths.append(path)
        return post_raw(client, path, **kwargs)

    monkeypatch.setattr(Client, "post_crypto_api_raw", recording)

    ran = run_section()

    assert ran.outcome(RAW) == RAW_RESTED
    (placement,) = ran.raw_posted()
    assert placement.url.params["account_number"] == ACCOUNT_NUMBER
    body = json.loads(placement.content)
    assert {key: body[key] for key in ("symbol", "side", "type")} == {
        "symbol": SYMBOL,
        "side": "buy",
        "type": "limit",
    }
    assert body["limit_order_config"] == {
        "asset_quantity": SMALLEST,
        "limit_price": LIMIT_PRICE,
        "time_in_force": "gtc",
    }
    assert str(uuid.UUID(body["client_order_id"])) == body["client_order_id"]
    order_id = raw_id(api)
    assert [str(request.url) for request in raw_cancels(ran, api)] == [
        f"{ORDERS_URL}{order_id}/cancel/"
    ]
    assert raw_paths == [
        f"/api/v2/crypto/trading/orders/?account_number={ACCOUNT_NUMBER}",
        f"/api/v2/crypto/trading/orders/{order_id}/cancel/",
    ]
    assert api.orders[order_id]["state"] == "canceled"
    (screen,) = [block for block in ran.screens if block[0] == f"step: {RAW}"]
    assert f"request: POST {ORDERS_URL}?account_number={{API}}" in screen
    assert "most it can cost: 0.3000001" in screen
    assert CANCEL_NOTE in screen
    assert_nothing_secret_printed(ran, api)


def test_a_declined_raw_v2_limit_buy_sends_nothing_and_keeps_the_tag(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    api: OfficialApi,
    tmp_path: Path,
) -> None:
    write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
    final_gate_scenario()
    git = ScriptedGit(API_CHANGE)
    typed = f"{APPROVAL_WORD}\n" * (len(WRITES) - 1) + "no\n"

    ran = launch_on_an_api_change(final_gate_setup(typed, confirm=APPROVAL_WORD), http, git)

    assert ran.outcome(RAW) == "declined"
    assert ran.raw_posted() == []
    assert not any(line.startswith("still open") for line in ran.outside)
    assert ran.outside[-1] == f"{PASSED_TAG} not moved: not run: {RAW}"
    assert ran.code == 0


def test_a_refused_raw_v2_limit_buy_prints_its_masked_reason_and_stops_with_the_order_listed(
    run_section: RunSection, api: OfficialApi
) -> None:
    # GIVEN a refusal whose reason names the official API account's number
    api.raw = FinalGateRefusal(400, {"account_number": [f"{ACCOUNT_NUMBER} isn't yours"]})

    ran = run_section()

    assert ran.outcome(RAW) == RAW_REFUSED
    assert ran.after(RAW) == "reason: account_number: {API} isn't yours"
    assert_nothing_secret_printed(ran, api)
    # What a v2 4xx means is unchecked live, so the refused order may still have been placed
    assert ran.outside[-2:] == [
        f"stopped at {RAW}: may have been placed, RequestRefusedError, status 400; "
        f"check the app{named(ran)}",
        f"still open: {RAW}",
    ]
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(
    "number",
    [
        pytest.param("synthetic api/7q3+x", id="space slash plus"),
        # Its encoded form, "...%252", holds the number itself.
        pytest.param("synthetic-api-7q3%2", id="encoded holds it"),
    ],
)
def test_the_raw_v2_limit_buy_masks_an_account_number_its_query_encodes_on_screen_and_reason(
    run_section: RunSection, api: OfficialApi, number: str
) -> None:
    # GIVEN an account number the query writes percent-encoded, and a 500 naming it both ways
    api.account_number = number
    encoded = quote_plus(api.account_number)
    assert encoded != api.account_number
    api.raw = FinalGateRefusal(500, {"detail": [f"{api.account_number} {encoded}"]})

    ran = run_section()

    (placement,) = ran.raw_posted()
    assert placement.url.params["account_number"] == api.account_number
    (screen,) = [block for block in ran.screens if block[0] == f"step: {RAW}"]
    assert f"request: POST {ORDERS_URL}?account_number={{API}}" in screen
    assert "reason: detail: {API} {API}" in ran.outside
    assert_nothing_secret_printed(ran, api)


def test_a_raw_v2_limit_buy_that_never_connected_skips_as_not_sent(
    run_section: RunSection, api: OfficialApi
) -> None:
    api.raw = httpx2.ConnectError("planted")

    ran = run_section()

    assert ran.outcome(RAW) == "skipped, order not sent, ConnectionFailedError, no status"
    assert not any(line.startswith("still open") for line in ran.outside)
    assert ran.code == 0


PLANTED_NUMBER = {"detail": [f"planted for {ACCOUNT_NUMBER}"]}
"""A body that names the official API account's number, which its reason line masks."""


@pytest.mark.parametrize(
    ("raw", "reply", "kind"),
    [
        *(
            pytest.param(
                FinalGateRefusal(status, PLANTED_NUMBER),
                "order",
                f"{kind}, status {status}",
                id=str(status),
            )
            for status, kind in (
                (401, "CryptoApiKeysRefusedError"),
                (403, "RequestRefusedError"),
                (404, "RequestRefusedError"),
                (429, "RetryLaterError"),
            )
        ),
        pytest.param(
            FinalGateRefusal(408, PLANTED_NUMBER),
            "order",
            "RequestRefusedError, status 408",
            id="408",
        ),
        pytest.param(
            FinalGateRefusal(409, PLANTED_NUMBER),
            "order",
            "RequestRefusedError, status 409",
            id="409",
        ),
        pytest.param(
            FinalGateRefusal(500, PLANTED_NUMBER),
            "order",
            "RequestRefusedError, status 500",
            id="500",
        ),
        pytest.param(
            httpx2.ReadTimeout("planted"), "order", "RequestTimeoutError, no status", id="timeout"
        ),
        pytest.param(
            "ok",
            "html",
            "UnexpectedResponseError, status 201, body is not JSON",
            id="not-json",
        ),
    ],
)
def test_a_raw_v2_limit_buy_that_may_have_been_placed_stops_the_run_and_stays_listed_open(
    run_section: RunSection, api: OfficialApi, raw: Answer, reply: str, kind: str
) -> None:
    api.raw = raw
    api.raw_reply = reply

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {RAW}: may have been placed, {kind}; check the app{named(ran)}",
        f"still open: {RAW}",
    ]
    if isinstance(raw, FinalGateRefusal):
        assert "reason: detail: planted for {API}" in ran.outside
    assert_nothing_secret_printed(ran, api)
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize("reply", ["empty", "string", "list", "no id", "slash id", "word id"])
def test_a_raw_v2_answer_with_no_order_id_stops_the_run_and_stays_listed_open(
    run_section: RunSection, api: OfficialApi, reply: str
) -> None:
    api.raw_reply = reply

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {RAW}: may have been placed, answer holds no usable order id{named(ran)}",
        f"still open: {RAW}",
    ]
    assert raw_cancels(ran, api) == []
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize("reply", ["other client id", "no client id"])
def test_a_raw_v2_answer_not_naming_the_client_order_id_sent_stops_and_stays_listed_open(
    run_section: RunSection, api: OfficialApi, reply: str
) -> None:
    api.raw_reply = reply

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {RAW}: may have been placed, answer doesn't name the client order id sent"
        f"{named(ran)}",
        f"still open: {RAW}",
    ]
    assert raw_cancels(ran, api) == []
    assert ran.code == FAILED_EXIT


def test_a_lost_session_at_the_raw_v2_post_stops_with_the_setup_message_and_lists_it_open(
    run_section: RunSection, api: OfficialApi
) -> None:
    api.raw = FullLoginRequiredError()

    ran = run_section()

    assert ran.outside[-2:] == [SETUP_MESSAGE, f"still open: {RAW}"]
    assert len(ran.raw_posted()) == 1
    assert ran.code == FAILED_EXIT


def raw_order_read(api: OfficialApi, request: httpx2.Request) -> bool:
    """Whether ``request`` reads the raw v2 limit buy's order by its id."""
    return by_id(request) and any(order_id in str(request.url) for order_id in api.raw_ids)


RAW_CANCEL_REPLY = (
    "cancel confirmed, reply application/json, status 200; time in force answered: gtc"
)
"""How the raw v2 limit buy's line ends after a cancel answered with a JSON string."""


@pytest.mark.parametrize("state", ["pending", "queued"])
def test_a_raw_v2_order_answered_in_a_state_neither_open_nor_ended_is_cancelled_anyway(
    run_section: RunSection, api: OfficialApi, state: str
) -> None:
    # GIVEN v2 answering the order in a state other than `open`, which its read then shows too
    api.raw_state = state

    ran = run_section()

    assert ran.outcome(RAW) == f"{state} when placed; {state} before its cancel, {RAW_CANCEL_REPLY}"
    assert len(raw_cancels(ran, api)) == 1
    assert api.orders[raw_id(api)]["state"] == "canceled"
    assert not any(line.startswith(("still open", "round trip")) for line in ran.outside)
    assert ran.code == 0


@pytest.mark.parametrize(
    ("state", "left"),
    [
        pytest.param("filled", [f"round trip unfinished: {RAW}"], id="filled"),
        pytest.param("canceled", [], id="canceled"),
        pytest.param("failed", [], id="failed"),
    ],
)
def test_a_raw_v2_order_answered_and_read_ended_or_filled_stops_uncancelled_listing_what_it_leaves(
    run_section: RunSection, api: OfficialApi, state: str, left: list[str]
) -> None:
    api.raw_state = state

    ran = run_section()

    assert ran.outside[-1 - len(left) :] == [
        f"stopped at {RAW}: {state} when placed; {state} before its cancel{named(ran)}",
        *left,
    ]
    assert raw_cancels(ran, api) == []
    assert ran.code == FAILED_EXIT


def test_a_raw_v2_order_found_pending_before_its_cancel_is_cancelled_anyway(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the order answered `open`, then reading `pending` until its cancel takes
    def pending(request: httpx2.Request) -> None:
        if raw_order_read(api, request) and api.orders[raw_id(api)]["state"] == "open":
            api.orders[raw_id(api)]["state"] = "pending"

    answer_first(http, api, monkeypatch, pending)

    ran = run_section()

    assert ran.outcome(RAW) == f"pending before its cancel, {RAW_CANCEL_REPLY}"
    assert len(raw_cancels(ran, api)) == 1
    assert not any(line.startswith(("still open", "round trip")) for line in ran.outside)
    assert ran.code == 0


def test_a_raw_v2_order_found_part_filled_before_its_cancel_is_cancelled_then_left_to_sell_back(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the order reading part filled at the read before its cancel; the cancel ends it
    def part_filled(request: httpx2.Request) -> None:
        order = api.orders[raw_id(api)] if api.raw_ids else None
        if raw_order_read(api, request) and order is not None and order["state"] == "open":
            order["state"] = "partially_filled"
            order["filled_asset_quantity"] = "0.000001"

    answer_first(http, api, monkeypatch, part_filled)

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {RAW}: canceled after a partial fill{named(ran)}",
        f"round trip unfinished: {RAW}",
    ]
    assert len(raw_cancels(ran, api)) == 1
    assert ran.code == FAILED_EXIT


def test_a_raw_v2_order_not_read_before_its_cancel_is_cancelled_anyway(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the first read of the order by its id answered 404, the read-back answered
    reads: list[httpx2.Request] = []

    def first_read_missing(request: httpx2.Request) -> FinalGateRefusal | None:
        if not raw_order_read(api, request):
            return None
        reads.append(request)
        return FinalGateRefusal(404, {"detail": "Not found."}) if len(reads) == 1 else None

    answer_first(http, api, monkeypatch, first_read_missing)

    ran = run_section()

    assert ran.outcome(RAW) == (
        f"not read before its cancel, RequestRefusedError, status 404, {RAW_CANCEL_REPLY}"
    )
    assert len(raw_cancels(ran, api)) == 1
    assert api.orders[raw_id(api)]["state"] == "canceled"
    assert not any(line.startswith(("still open", "round trip")) for line in ran.outside)
    assert ran.code == 0


def test_a_raw_v2_order_no_read_finds_is_cancelled_then_stops_named_and_still_open(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN every read of the order by its id answered 404, as a v1 read of a v2 order might be
    answer_first(
        http,
        api,
        monkeypatch,
        lambda request: (
            FinalGateRefusal(404, {"detail": "Not found."})
            if raw_order_read(api, request)
            else None
        ),
    )

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {RAW}: RequestRefusedError, status 404{named(ran)}",
        f"still open: {RAW}",
    ]
    assert len(raw_cancels(ran, api)) == 1
    assert ran.code == FAILED_EXIT


def test_a_raw_v2_order_found_filled_before_its_cancel_stops_as_a_round_trip_unfinished(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the raw v2 limit buy's order reading `filled` once the step reads it by id
    def filled(request: httpx2.Request) -> None:
        if raw_order_read(api, request):
            api.orders[raw_id(api)]["state"] = "filled"

    answer_first(http, api, monkeypatch, filled)

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {RAW}: filled before its cancel{named(ran)}",
        f"round trip unfinished: {RAW}",
    ]
    assert raw_cancels(ran, api) == []
    assert ran.code == FAILED_EXIT


def test_a_raw_v2_cancel_that_fails_stops_with_the_order_still_open(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_its_cancel(request: httpx2.Request) -> FinalGateRefusal | None:
        if request.method == "POST" and any(
            request.url.path.endswith(f"/{order_id}/cancel/") for order_id in api.raw_ids
        ):
            return FinalGateRefusal(400, {"detail": FINAL_GATE_REASON})
        return None

    answer_first(http, api, monkeypatch, refuse_its_cancel)

    ran = run_section()

    assert ran.outside[-2:] == [
        f"stopped at {RAW}: cancel RequestRefusedError, status 400{named(ran)}",
        f"still open: {RAW}",
    ]
    assert api.orders[raw_id(api)]["state"] == "open"
    assert ran.code == FAILED_EXIT


def test_a_raw_v2_limit_buy_whose_account_read_holds_no_number_skips_unsent(
    run_section: RunSection, api: OfficialApi, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the account read answered without its number from the raw step's pair read on: the
    # first pair read after the section's other orders are placed and cancelled
    raw_step: list[bool] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        request.read()
        url = str(request.url).split("?", 1)[0]
        settled = len(api.orders) == 1 + len(STOPS) and all(
            order["state"] == "canceled" for order in api.placed
        )
        if settled and url == PAIRS_URL:
            raw_step.append(True)
        if not (raw_step and request.method == "GET" and url == ACCOUNT_URL):
            return api.dispatch(request)
        unnumbered = {key: value for key, value in account().items() if key != "account_number"}
        http.add("GET", str(request.url), json=unnumbered)
        return api._handle(request)

    monkeypatch.setattr(http, "handle", handle)

    ran = run_section()

    assert ran.outcome(RAW) == "skipped, crypto API account number not read"
    assert ran.raw_posted() == []
    assert not any(block[0] == f"step: {RAW}" for block in ran.screens)


# The planned figures on the confirmation screen.


def planned(ran: FinalGateRun) -> list[str]:
    return [line for line in ran.confirmation if line.startswith(PLANNED_PREFIX)]


def test_the_screen_plans_each_order_with_the_figures_its_own_screen_then_takes(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    ran = run_section()

    assert planned(ran) == PLANNED
    assert ran.posted()[0]["limit_order_config"]["limit_price"] == LIMIT_PRICE
    assert ran.outcome(LIMIT) == "resting, time in force answered: gtc"
    assert ran.code == 0
    assert_nothing_secret_printed(ran, api)


def test_without_a_key_file_each_order_plans_as_its_skip_reason(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    ran = run_section(keys=False)

    assert planned(ran) == [f"planned {step}: no key file" for step in WRITES]
    assert ran.official() == []


def test_a_run_declined_at_the_screen_plans_the_orders_and_sends_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    tmp_path: Path,
    api: OfficialApi,
) -> None:
    write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE_ALL, confirm="no")
    arguments = dataclasses.replace(scenario.arguments, selection=selecting(API_SECTION, "--only"))

    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = Ran(setup, code, http)
    assert planned(ran) == PLANNED
    assert ran.official()
    assert ran.outside[-1] == f"stopped at confirmation: {CONFIRMATION_DECLINED}"
    assert non_gets(http) == []


def test_a_cookie_the_official_api_sets_only_on_a_planned_read_is_named_by_the_cookie_check(
    run_section: RunSection,
    api: OfficialApi,
) -> None:
    # GIVEN a cookie on the first official reply only, which answers the limit buy's plan
    api.cookie = f"rh_trading={COOKIE_VALUE}; Path=/"
    api.cookie_replies = 1

    ran = run_section()

    assert planned(ran)[0] == PLANNED[0]
    assert (
        ran.outcome(COOKIES)
        == "set: trading.robinhood.com rh_trading; reaches api.robinhood.com: no"
    )
    assert_nothing_secret_printed(ran, api)
