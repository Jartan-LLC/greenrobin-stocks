"""The official API's live case module.

Each case's call runs in-process against a ``create_autospec`` stand-in for ``Client``,
which records the calls and checks their arguments against the real signatures, in both
modes. Then every case of the module runs in no-access mode through the live runner, on a
harness ``Client`` whose mock answers each signed GET 401 with a plain-text body, as
Robinhood answers a refused key. The assertions name this module's cases and entries only.
"""

import json
import os
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import create_autospec

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiKeysRefusedError,
    CryptoApiTradingPair,
    RequestRefusedError,
)
from greenrobin_stocks._crypto_trading_api import reads
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import ACCOUNT, HOLDINGS
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
    clients_in,
)
from tests.harness import FakeClock, build_client
from tests.integration import registry
from tests.integration.cases import crypto_trading_api as module
from tests.integration.cases.crypto_trading_api import (
    FakeKeysAccepted,
    NoAccessRefused,
    NoKeyFile,
)
from tests.integration.live_run import CaseRunner, Value
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase
from tests.integration.report import result_line

pytestmark = pytest.mark.unit

LOAD = "load_crypto_api_keys"
READS = (
    "get_crypto_api_account",
    "get_crypto_api_trading_pairs",
    "get_crypto_api_holdings",
    "get_crypto_api_trading_pairs_by_symbols",
    "get_crypto_api_best_bid_ask",
    "get_crypto_api_estimated_price",
)
DEPENDENT = (
    "get_crypto_api_trading_pairs_by_symbols",
    "get_crypto_api_best_bid_ask",
    "get_crypto_api_estimated_price",
)
# Each read's fixed no-access inputs.
FIXED: dict[str, tuple[object, ...]] = {
    "get_crypto_api_account": (),
    "get_crypto_api_trading_pairs": (),
    "get_crypto_api_holdings": (),
    "get_crypto_api_trading_pairs_by_symbols": ("BTC-USD",),
    "get_crypto_api_best_bid_ask": ("BTC-USD",),
    "get_crypto_api_estimated_price": ("BTC-USD", "1", "ask"),
}
REFUSED_TEXT = "An API credential matching the passed in api key was not found."
TRADABLE = "tradable"
# A tradable pair quoted in BTC, an untradable USD pair listed before the tradable one, and a
# tradable USD pair without a symbol.
PAIRS = [
    build(
        CryptoApiTradingPair,
        {"symbol": "ETH-BTC", "quote_code": "BTC", "min_order_size": "0.01", "status": TRADABLE},
    ),
    build(
        CryptoApiTradingPair,
        {"symbol": "DAI-USD", "quote_code": "USD", "min_order_size": "1", "status": "untradable"},
    ),
    build(
        CryptoApiTradingPair,
        {
            "symbol": "BTC-USD",
            "quote_code": "USD",
            "min_order_size": "0.000001000",
            "status": TRADABLE,
        },
    ),
    build(CryptoApiTradingPair, {"symbol": None, "quote_code": "USD", "status": TRADABLE}),
]


def own_case(method: str) -> ReadCase:
    (case,) = [c for c in module.CASES if c.method == method]
    return case


def stand_in() -> Any:
    return create_autospec(Client, instance=True)


def without_key_file(client: Any, written: list[dict[str, Any]]) -> None:
    """Make the stand-in's default load find no file, and record each file it loads."""

    def load(*, path: Path | None = None) -> None:
        if path is None:
            raise FileNotFoundError("synthetic: no key file")
        written.append({"path": path, "content": json.loads(Path(path).read_text("utf-8"))})

    client.load_crypto_api_keys.side_effect = load


def assert_no_key_written(client: Any) -> None:
    client.set_crypto_api_keys.assert_not_called()
    client.save_crypto_api_keys.assert_not_called()


# The module's declarations


def test_the_module_declares_the_load_case_and_the_read_cases():
    assert {c.method for c in module.CASES} >= {LOAD, *READS}
    for method in (LOAD, *READS):
        case = own_case(method)
        assert case.skip_on == ()
        assert case.source == ("get_crypto_api_trading_pairs" if method in DEPENDENT else None)


def test_the_key_writers_are_never_called_entries_of_the_session_kind():
    assert set(module.NEVER_CALL) >= {
        NeverCall("set_crypto_api_keys", Kind.SESSION),
        NeverCall("save_crypto_api_keys", Kind.SESSION),
    }


def test_the_registry_collects_the_module_and_covers_its_methods():
    collected = registry.collect()

    assert {c.method for c in collected.cases} >= {LOAD, *READS}
    assert set(collected.never_call) >= set(module.NEVER_CALL)
    covered = {LOAD, *READS, "set_crypto_api_keys", "save_crypto_api_keys"}
    assert covered.isdisjoint(registry.uncovered(Client, collected))


def test_the_fixed_inputs_are_public_and_one_sided():
    assert (module.NO_ACCESS_SYMBOL, module.NO_ACCESS_QUANTITY, module.NO_ACCESS_SIDE) == (
        "BTC-USD",
        "1",
        "ask",
    )


# Owner mode: the key file loads


@pytest.mark.parametrize(
    "method", ["get_crypto_api_account", "get_crypto_api_trading_pairs", "get_crypto_api_holdings"]
)
def test_owner_mode_calls_the_read_once_and_returns_its_answer(method: str, tmp_path: Path):
    client = stand_in()

    value = own_case(method).call(CaseContext(client, None, tmp_path))

    client.load_crypto_api_keys.assert_called_once_with()
    getattr(client, method).assert_called_once_with()
    assert value is getattr(client, method).return_value
    assert list(tmp_path.iterdir()) == []
    assert_no_key_written(client)


def test_owner_mode_reads_every_source_pair_by_its_symbol(tmp_path: Path):
    client = stand_in()
    method = "get_crypto_api_trading_pairs_by_symbols"

    value = own_case(method).call(CaseContext(client, PAIRS, tmp_path))

    getattr(client, method).assert_called_once_with(["ETH-BTC", "DAI-USD", "BTC-USD"])
    assert value is getattr(client, method).return_value


def test_owner_mode_reads_the_best_bid_ask_of_the_tradable_pairs_only(tmp_path: Path):
    client = stand_in()
    method = "get_crypto_api_best_bid_ask"

    value = own_case(method).call(CaseContext(client, PAIRS, tmp_path))

    getattr(client, method).assert_called_once_with(["ETH-BTC", "BTC-USD"])
    assert value is getattr(client, method).return_value


def test_owner_mode_estimates_the_first_tradable_usd_pair_at_its_minimum_order_size(
    tmp_path: Path,
):
    client = stand_in()

    own_case("get_crypto_api_estimated_price").call(CaseContext(client, PAIRS, tmp_path))

    client.get_crypto_api_estimated_price.assert_called_once_with(
        "BTC-USD", Decimal("0.000001000"), "ask"
    )


@pytest.mark.parametrize(
    "pairs",
    [
        pytest.param(PAIRS[:1], id="no-usd-pair"),
        pytest.param(PAIRS[:2], id="no-tradable-usd-pair"),
        pytest.param(PAIRS[3:], id="usd-pair-without-symbol"),
        pytest.param(
            [
                build(
                    CryptoApiTradingPair,
                    {"symbol": "BTC-USD", "quote_code": "USD", "status": TRADABLE},
                )
            ],
            id="usd-pair-without-minimum",
        ),
    ],
)
def test_owner_mode_without_a_usable_tradable_usd_pair_fails_the_estimate(
    pairs: list[CryptoApiTradingPair], tmp_path: Path
):
    client = stand_in()

    with pytest.raises(LookupError):
        own_case("get_crypto_api_estimated_price").call(CaseContext(client, pairs, tmp_path))

    client.get_crypto_api_estimated_price.assert_not_called()


def test_owner_mode_load_case_returns_what_the_load_returns(tmp_path: Path):
    client = stand_in()

    assert own_case(LOAD).call(CaseContext(client, None, tmp_path)) is None
    client.load_crypto_api_keys.assert_called_once_with()


def test_a_malformed_owner_key_file_fails_the_case(tmp_path: Path):
    client = stand_in()
    client.load_crypto_api_keys.side_effect = ValueError("synthetic: not a key file")

    for method in (LOAD, "get_crypto_api_account"):
        with pytest.raises(ValueError, match="synthetic"):
            own_case(method).call(CaseContext(client, None, tmp_path))
    client.get_crypto_api_account.assert_not_called()


# No-access mode: no key file


def test_no_access_load_case_reports_no_key_file(tmp_path: Path):
    client = stand_in()
    without_key_file(client, [])

    assert own_case(LOAD).call(CaseContext(client, None, tmp_path)) == NoKeyFile()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("method", READS)
def test_no_access_mode_loads_fake_keys_and_reports_the_refusal(method: str, tmp_path: Path):
    client = stand_in()
    written: list[dict[str, Any]] = []
    without_key_file(client, written)
    getattr(client, method).side_effect = CryptoApiKeysRefusedError(
        method="GET", url=OFFICIAL_HOST + "/api/", status=401, body=REFUSED_TEXT
    )
    source = NoAccessRefused() if method in DEPENDENT else None

    value = own_case(method).call(CaseContext(client, source, tmp_path))

    assert value == NoAccessRefused()
    getattr(client, method).assert_called_once_with(*FIXED[method])
    (loaded,) = written
    assert Path(loaded["path"]).parent == tmp_path
    assert Path(loaded["path"]).name.endswith(".crypto-api-keys.json")
    assert loaded["content"] == {
        "format": "greenrobin_stocks.crypto_api_keys",
        "version": 1,
        "api_key": FAKE_API_KEY,
        "private_key": FAKE_PRIVATE_KEY,
    }
    assert_no_key_written(client)


@pytest.mark.parametrize("method", READS)
def test_no_access_mode_fails_when_the_fake_keys_get_an_answer(method: str, tmp_path: Path):
    client = stand_in()
    without_key_file(client, [])

    with pytest.raises(FakeKeysAccepted) as raised:
        own_case(method).call(CaseContext(client, NoAccessRefused(), tmp_path))

    assert raised.value.__context__ is None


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


@pytest.mark.parametrize(
    ("marker", "name"), [(NoAccessRefused(), "NoAccessRefused"), (NoKeyFile(), "NoKeyFile")]
)
def test_the_markers_report_by_class_name(marker: object, name: str):
    assert result_line("get_crypto_api_account", marker) == f"get_crypto_api_account: {name}"


# Every case, through the live runner, on a 401 mock


@pytest.fixture
def case_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The runner's temporary directories, made under ``tmp_path / "cases"``."""
    cases = tmp_path / "cases"
    cases.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(cases))
    return cases


def refused_client(http: HttpMock, tmp_path: Path, clock: FakeClock) -> Client:
    """A harness ``Client`` with no key file, whose mock answers every v1 read path 401; the
    holdings case is refused at its account read.
    """
    for path in (
        reads.ACCOUNT_PATH,
        reads.TRADING_PAIRS_PATH,
        reads.BEST_BID_ASK_PATH,
        reads.ESTIMATED_PRICE_PATH,
    ):
        http.get(OFFICIAL_HOST + path, status=401, body=REFUSED_TEXT)
    base, _ = clients_in(session_path=str(tmp_path / "tokens"))

    class GuardedClient(base):
        def set_crypto_api_keys(self, api_key: str, private_key: str) -> None:
            raise AssertionError("a never-call method was called")

        def save_crypto_api_keys(self, *, path: str | os.PathLike[str] | None = None) -> None:
            raise AssertionError("a never-call method was called")

    return build_client(GuardedClient, handler=http.handle, clock=clock)


def test_every_case_reports_no_access_on_a_401_mock_with_signed_gets_only(
    http: HttpMock, tmp_path: Path, case_dirs: Path
):
    clock = FakeClock()
    client = refused_client(http, tmp_path, clock)
    runner = CaseRunner(registry.Registry(module.CASES, module.NEVER_CALL), client)
    try:
        # The reads' own cases only: the orders' cases here are proven in their own tests.
        own = [case for case in module.CASES if case.method == LOAD or case.method in READS]
        outcomes = {case.method: runner.outcome(case) for case in own}
    finally:
        httpx2_client = client._state.http
        assert isinstance(httpx2_client, httpx2.Client)
        httpx2_client.close()

    assert outcomes[LOAD] == Value(NoKeyFile())
    for method in READS:
        assert outcomes[method] == Value(NoAccessRefused()), method
    assert len(http.calls) == len(READS)
    paths = [call.request.url.raw_path.decode() for call in http.calls]
    assert paths.count(ACCOUNT) == 2, "the account read and the holdings read each read the account"
    assert not any(path.startswith(HOLDINGS) for path in paths)
    for call in http.calls:
        assert call.request.method == "GET"
        assert call.request.url.host == "trading.robinhood.com"
        assert_signed(
            call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=clock.now()
        )
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == [Path("cases")]
