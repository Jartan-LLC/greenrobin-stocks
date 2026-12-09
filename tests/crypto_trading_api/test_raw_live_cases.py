"""The raw methods' live cases: the raw GET and the sign case, and the raw POST never called.

Each case's call runs in-process against a ``create_autospec`` stand-in for ``Client``, as
``test_reads_live_cases.py`` does. The sign case then runs through the live runner on a
harness ``Client`` with no key file, to check what the report prints and that nothing is sent.
"""

import json
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import create_autospec

import httpx2
import pytest

from greenrobin_stocks import Client, CryptoApiKeysRefusedError
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY, clients_in
from tests.harness import FakeClock, build_client
from tests.integration import registry
from tests.integration.cases import crypto_trading_api as module
from tests.integration.cases.crypto_trading_api import NoAccessRefused
from tests.integration.live_run import CaseRunner, Value
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase
from tests.integration.report import result_line

pytestmark = pytest.mark.unit

RAW_GET = "get_crypto_api_raw"
SIGN = "sign_crypto_api_request"
RAW_PATH = "/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD"
REFUSED_TEXT = "An API credential matching the passed in api key was not found."
FAKE_FILE = {
    "format": "greenrobin_stocks.crypto_api_keys",
    "version": 1,
    "api_key": FAKE_API_KEY,
    "private_key": FAKE_PRIVATE_KEY,
}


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


def test_the_module_declares_the_raw_get_and_sign_cases_and_never_calls_the_raw_post():
    assert module.RAW_PATH == RAW_PATH
    for method in (RAW_GET, SIGN):
        case = own_case(method)
        assert (case.source, case.skip_on) == (None, ())
    assert "post_crypto_api_raw" not in {c.method for c in module.CASES}
    assert NeverCall("post_crypto_api_raw", Kind.ORDER) in module.NEVER_CALL


def test_the_registry_covers_the_raw_methods():
    collected = registry.collect()

    assert {RAW_GET, SIGN} <= {c.method for c in collected.cases}
    uncovered = registry.uncovered(Client, collected)
    assert {RAW_GET, "post_crypto_api_raw", SIGN}.isdisjoint(uncovered)


def test_owner_mode_gets_v2_best_bid_ask_through_the_raw_get(tmp_path: Path):
    client = stand_in()

    value = own_case(RAW_GET).call(CaseContext(client, None, tmp_path))

    client.load_crypto_api_keys.assert_called_once_with()
    client.get_crypto_api_raw.assert_called_once_with(RAW_PATH)
    assert value is client.get_crypto_api_raw.return_value
    client.post_crypto_api_raw.assert_not_called()
    assert list(tmp_path.iterdir()) == []


def test_no_access_mode_raw_get_reports_the_refusal(tmp_path: Path):
    client = stand_in()
    written: list[dict[str, Any]] = []
    without_key_file(client, written)
    client.get_crypto_api_raw.side_effect = CryptoApiKeysRefusedError(
        method="GET", url=OFFICIAL_HOST + "/api/", status=401, body=REFUSED_TEXT
    )

    value = own_case(RAW_GET).call(CaseContext(client, None, tmp_path))

    assert value == NoAccessRefused()
    client.get_crypto_api_raw.assert_called_once_with(RAW_PATH)
    (loaded,) = written
    assert Path(loaded["path"]).parent == tmp_path
    assert loaded["content"] == FAKE_FILE


def test_the_sign_case_signs_with_the_owners_keys_and_sends_nothing(tmp_path: Path):
    client = stand_in()

    value = own_case(SIGN).call(CaseContext(client, None, tmp_path))

    client.load_crypto_api_keys.assert_called_once_with()
    client.sign_crypto_api_request.assert_called_once_with("GET", RAW_PATH)
    assert value is client.sign_crypto_api_request.return_value
    client.get_crypto_api_raw.assert_not_called()
    client.post_crypto_api_raw.assert_not_called()
    assert list(tmp_path.iterdir()) == []


def test_with_no_key_file_the_sign_case_signs_with_the_fake_keys_and_sends_nothing(
    tmp_path: Path,
):
    client = stand_in()
    written: list[dict[str, Any]] = []
    without_key_file(client, written)

    value = own_case(SIGN).call(CaseContext(client, None, tmp_path))

    (loaded,) = written
    assert Path(loaded["path"]).parent == tmp_path
    assert loaded["content"] == FAKE_FILE
    client.sign_crypto_api_request.assert_called_once_with("GET", RAW_PATH)
    assert value is client.sign_crypto_api_request.return_value
    client.get_crypto_api_raw.assert_not_called()
    client.set_crypto_api_keys.assert_not_called()
    client.save_crypto_api_keys.assert_not_called()


def test_the_sign_case_reports_three_entries(
    http: HttpMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    cases = tmp_path / "cases"
    cases.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(cases))
    base, _ = clients_in(session_path=str(tmp_path / "tokens"))
    client = build_client(base, handler=http.handle, clock=FakeClock())
    runner = CaseRunner(registry.Registry(module.CASES, module.NEVER_CALL), client)
    try:
        outcome = runner.outcome(own_case(SIGN))
    finally:
        httpx2_client = client._state.http
        assert isinstance(httpx2_client, httpx2.Client)
        httpx2_client.close()

    assert isinstance(outcome, Value)
    assert result_line(SIGN, outcome.value) == f"{SIGN}: 3 entries"
    assert http.calls == []
