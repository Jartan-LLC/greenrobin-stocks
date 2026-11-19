"""The orders' live cases and never-call entries (ST-001 AC-001-9, ST-002 AC-002-7; SD-9), in-process.

Each read case's call runs against a ``create_autospec`` stand-in for ``Client``, in both
modes. Then this scope's three cases run in no-access mode through the live runner, on a
harness ``Client`` whose mock answers each signed GET 401 with a plain-text body. The
assertions name this scope's cases and entries only, or check a subset (R-37 item 3): the
live case module and the registry hold other scopes' declarations too.
"""

import json
import os
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import create_autospec

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiKeysRefusedError,
    CryptoApiOrder,
    RequestRefusedError,
)
from greenrobin_stocks._crypto_trading_api.order_calls import ORDERS_PATH
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
    clients_in,
)
from tests.harness import FakeClock, build_client
from tests.integration import registry
from tests.integration.cases import crypto_trading_api as module
from tests.integration.cases.crypto_trading_api import FakeKeysAccepted, NoAccessRefused
from tests.integration.live_run import CaseRunner, Value
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase

pytestmark = pytest.mark.unit

PLACEMENTS = (
    "order_crypto_api_market",
    "order_crypto_api_limit",
    "order_crypto_api_stop_loss",
    "order_crypto_api_stop_limit",
)
CANCELS = ("cancel_crypto_api_order", "cancel_all_crypto_api_orders")
ORDER_ENTRIES = {NeverCall(method, Kind.ORDER) for method in (*PLACEMENTS, *CANCELS)}
LIST = "get_all_crypto_api_orders"
OPEN = "get_all_open_crypto_api_orders"
INFO = "get_crypto_api_order_info"
READS = (LIST, OPEN, INFO)
NO_ACCESS_ORDER_ID = "00000000-0000-0000-0000-000000000000"
# Each read's fixed no-access inputs.
FIXED: dict[str, tuple[object, ...]] = {LIST: (), OPEN: (), INFO: (NO_ACCESS_ORDER_ID,)}
REFUSED_TEXT = "An API credential matching the passed in api key was not found."
ORDERS = [
    build(CryptoApiOrder, {"id": "synthetic-order-1", "state": "filled"}),
    build(CryptoApiOrder, {"id": "synthetic-order-2", "state": "open"}),
]


def own_case(method: str) -> ReadCase:
    (case,) = [c for c in module.CASES if c.method == method]
    return case


def stand_in() -> Any:
    return create_autospec(Client, instance=True)


def without_key_file(client: Any, written: list[Path]) -> None:
    """Make the stand-in's default load find no file, and record each file it loads."""

    def load(*, path: Path | None = None) -> None:
        if path is None:
            raise FileNotFoundError("synthetic: no key file")
        written.append(Path(path))

    client.load_crypto_api_keys.side_effect = load


# The module's declarations


def test_each_placement_and_cancel_is_a_never_called_entry_of_the_order_kind():
    assert set(module.NEVER_CALL) >= ORDER_ENTRIES


def test_no_case_calls_a_placement_or_a_cancel():
    assert {case.method for case in module.CASES}.isdisjoint((*PLACEMENTS, *CANCELS))


def test_the_three_reads_have_one_case_each_and_the_order_read_takes_the_list():
    for method in READS:
        case = own_case(method)
        assert case.skip_on == ()
        assert case.source == (LIST if method == INFO else None)
    assert module.NO_ACCESS_ORDER_ID == NO_ACCESS_ORDER_ID


def test_each_of_the_nine_methods_is_a_client_method_the_registry_covers():
    collected = registry.collect()
    nine = {*PLACEMENTS, *CANCELS, *READS}

    assert nine <= {name for name in dir(Client) if not name.startswith("_")}
    assert set(collected.never_call) >= ORDER_ENTRIES
    assert {c.method for c in collected.cases} >= set(READS)
    assert nine.isdisjoint(registry.uncovered(Client, collected))


# Owner mode: the key file loads


@pytest.mark.parametrize("method", [LIST, OPEN])
def test_owner_mode_calls_the_read_once_and_returns_its_answer(method: str, tmp_path: Path):
    client = stand_in()

    value = own_case(method).call(CaseContext(client, None, tmp_path))

    client.load_crypto_api_keys.assert_called_once_with()
    getattr(client, method).assert_called_once_with()
    assert value is getattr(client, method).return_value
    client.cancel_crypto_api_order.assert_not_called()
    client.cancel_all_crypto_api_orders.assert_not_called()


def test_owner_mode_reads_the_first_listed_order_by_its_id(tmp_path: Path):
    client = stand_in()

    value = own_case(INFO).call(CaseContext(client, ORDERS, tmp_path))

    client.get_crypto_api_order_info.assert_called_once_with("synthetic-order-1")
    assert value is client.get_crypto_api_order_info.return_value


def test_owner_mode_fails_the_order_read_when_the_first_order_has_no_id(tmp_path: Path):
    client = stand_in()
    orders = [build(CryptoApiOrder, {"state": "open"}), *ORDERS]

    with pytest.raises(LookupError, match=r"^the first listed order has no id$"):
        own_case(INFO).call(CaseContext(client, orders, tmp_path))

    client.get_crypto_api_order_info.assert_not_called()


# No-access mode: no key file


@pytest.mark.parametrize("method", READS)
def test_no_access_mode_loads_fake_keys_and_reports_the_refusal(method: str, tmp_path: Path):
    client = stand_in()
    written: list[Path] = []
    without_key_file(client, written)
    getattr(client, method).side_effect = CryptoApiKeysRefusedError(
        method="GET", url=OFFICIAL_HOST + ORDERS_PATH, status=401, body=REFUSED_TEXT
    )
    source = NoAccessRefused() if method == INFO else None

    value = own_case(method).call(CaseContext(client, source, tmp_path))

    assert value == NoAccessRefused()
    getattr(client, method).assert_called_once_with(*FIXED[method])
    (loaded,) = written
    assert loaded.parent == tmp_path
    assert json.loads(loaded.read_text("utf-8"))["api_key"] == FAKE_API_KEY
    client.set_crypto_api_keys.assert_not_called()
    client.save_crypto_api_keys.assert_not_called()


@pytest.mark.parametrize("method", READS)
def test_no_access_mode_fails_when_the_fake_keys_get_an_answer(method: str, tmp_path: Path):
    client = stand_in()
    without_key_file(client, [])

    with pytest.raises(FakeKeysAccepted):
        own_case(method).call(CaseContext(client, NoAccessRefused(), tmp_path))


@pytest.mark.parametrize("method", READS)
def test_no_access_mode_lets_any_other_failure_through(method: str, tmp_path: Path):
    client = stand_in()
    without_key_file(client, [])
    forbidden = RequestRefusedError(
        method="GET", url=OFFICIAL_HOST + "/api/", status=403, body=None
    )
    getattr(client, method).side_effect = forbidden

    with pytest.raises(RequestRefusedError) as raised:
        own_case(method).call(CaseContext(client, NoAccessRefused(), tmp_path))

    assert raised.value is forbidden


# This scope's cases, through the live runner, on a 401 mock


@pytest.fixture
def case_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The runner's temporary directories, made under ``tmp_path / "cases"``."""
    cases = tmp_path / "cases"
    cases.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(cases))
    return cases


def refused_client(http: HttpMock, tmp_path: Path, clock: FakeClock) -> Client:
    """A harness ``Client`` with no key file, whose mock answers every order read 401."""
    for path in (ORDERS_PATH, f"{ORDERS_PATH}{NO_ACCESS_ORDER_ID}/"):
        http.get(OFFICIAL_HOST + path, status=401, body=REFUSED_TEXT)
    base, _ = clients_in(session_path=str(tmp_path / "tokens"))

    class GuardedClient(base):
        def set_crypto_api_keys(self, api_key: str, private_key: str) -> None:
            raise AssertionError("a never-call method was called")

        def save_crypto_api_keys(self, *, path: str | os.PathLike[str] | None = None) -> None:
            raise AssertionError("a never-call method was called")

        def cancel_crypto_api_order(self, order_id: str) -> CryptoApiOrder | None:
            raise AssertionError("a never-call method was called")

        def cancel_all_crypto_api_orders(self) -> list[CryptoApiOrder]:
            raise AssertionError("a never-call method was called")

    return build_client(GuardedClient, handler=http.handle, clock=clock)


def test_the_order_cases_report_no_access_on_a_401_mock_with_signed_gets_only(
    http: HttpMock, tmp_path: Path, case_dirs: Path
):
    clock = FakeClock()
    client = refused_client(http, tmp_path, clock)
    runner = CaseRunner(registry.Registry(module.CASES, module.NEVER_CALL), client)
    try:
        outcomes = {method: runner.outcome(own_case(method)) for method in READS}
    finally:
        httpx2_client = client._state.http
        assert isinstance(httpx2_client, httpx2.Client)
        httpx2_client.close()

    assert outcomes == dict.fromkeys(READS, Value(NoAccessRefused()))
    assert [call.request.url.raw_path.decode() for call in http.calls] == [
        ORDERS_PATH,
        ORDERS_PATH,
        f"{ORDERS_PATH}{NO_ACCESS_ORDER_ID}/",
    ]
    for call in http.calls:
        assert call.request.method == "GET"
        assert call.request.url.host == "trading.robinhood.com"
        assert_signed(
            call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=clock.now()
        )
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == [Path("cases")]
