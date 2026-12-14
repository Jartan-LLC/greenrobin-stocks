"""The refresh case offline: ``pair_rotated`` in-process, then child runs of ``test_refresh``.

Each child run is a separate ``python -m pytest -m integration`` from the checkout root,
through ``run_offline``, selecting ``test_refresh`` alone with verbose reporting, on the
real stored-session login and renewal routines. Its whole output must hold none of its
scenario's planted values.
"""

import builtins
import getpass
from pathlib import Path
from typing import NoReturn
from urllib.parse import urlsplit

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._accounts._records.urls import USER
from greenrobin_stocks._sessions import codec, wire
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import LoginKind
from tests.conftest import HttpMock
from tests.integration import test_live
from tests.integration.live_login import SETUP_MESSAGE
from tests.integration.live_run import STOP_RETURNCODE
from tests.integration.offline import OfflineRun, planted_record, run_offline
from tests.integration.scenarios import refresh_refused, refresh_rotates, refresh_unchanged
from tests.integration.test_live import pair_rotated

pytestmark = pytest.mark.unit

REFRESH = ["tests/integration/test_live.py::test_refresh", "-v", "-rA", "-l", "--tb=long"]

CHECK = ("GET", wire.CHECK_URL)
TOKEN = ("POST", wire.TOKEN_URL)
USER_READ = ("GET", USER)


def record(access_token: str, refresh_token: str) -> SessionRecord:
    return planted_record(access_token, refresh_token, "dev")


PAIR_A = record("acc-a", "ref-a")
PAIR_B = record("acc-b", "ref-b")


def planted_in(run: OfflineRun, planted: tuple[str, ...]) -> list[str]:
    return [value for value in planted if value in run.output]


def requests_without_query(run: OfflineRun) -> list[tuple[str, str]]:
    return [(method, urlsplit(url)._replace(query="").geturl()) for method, url in run.requests]


def test_pair_rotated_when_both_tokens_changed_and_the_file_holds_the_new_pair() -> None:
    assert pair_rotated(PAIR_A, PAIR_B, PAIR_B)


@pytest.mark.parametrize(
    ("after", "saved"),
    [
        pytest.param(record("acc-a", "ref-b"), record("acc-a", "ref-b"), id="access-same"),
        pytest.param(record("acc-b", "ref-a"), record("acc-b", "ref-a"), id="refresh-same"),
        pytest.param(PAIR_A, PAIR_A, id="both-same"),
        pytest.param(PAIR_B, None, id="no-file"),
        pytest.param(PAIR_B, PAIR_A, id="file-holds-another-pair"),
    ],
)
def test_pair_not_rotated(after: SessionRecord, saved: SessionRecord | None) -> None:
    assert not pair_rotated(PAIR_A, after, saved)


def test_the_entry_docstring_names_the_refresh_case_and_its_selection() -> None:
    doc = test_live.__doc__ or ""

    assert "make test-integration ARGS='tests/integration/test_live.py::test_refresh'" in doc


def _refuse_prompt(*_args: object, **_kwargs: object) -> NoReturn:
    raise AssertionError("a stored-session login prompted")


def test_the_refresh_rotates_the_pair_and_the_file_keeps_it(
    tmp_path: Path, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = run_offline(
        scenario=refresh_rotates.__name__,
        selection=REFRESH,
        plugins=[refresh_rotates.__name__],
        tmp_path=tmp_path,
    )

    assert run.exit_code == 0, run.output
    assert "refresh: pair rotated" in run.output.splitlines()
    assert requests_without_query(run) == [CHECK, TOKEN, USER_READ]
    assert planted_in(run, refresh_rotates.PLANTED) == []
    tokens = tmp_path / "home" / ".tokens"
    session_file = tokens / "robinhood.session.json"
    assert list((tmp_path / "home").rglob("*.session.json")) == [session_file]
    saved = codec.decode(session_file.read_bytes())
    assert saved is not None
    assert (saved.access_token, saved.refresh_token) == (
        refresh_rotates.ACCESS_TOKEN_B,
        refresh_rotates.REFRESH_TOKEN_B,
    )

    # AND WHEN a stored-session login reads that file afterwards
    http.get(wire.CHECK_URL, query=wire.CHECK_PARAMS, json={"next": None, "results": []})
    monkeypatch.setattr(builtins, "input", _refuse_prompt)
    monkeypatch.setattr(getpass, "getpass", _refuse_prompt)
    client = Client(session_path=tokens)
    try:
        client.login()
        state = client.get_login_state()
    finally:
        client.close()

    # THEN it is accepted with no refresh
    assert (state.logged_in, state.kind) == (True, LoginKind.STORED_SESSION)
    assert [call.request.method for call in http.calls] == ["GET"]
    authorization = http.calls[0].request.headers["Authorization"]
    assert authorization == f"Bearer {refresh_rotates.ACCESS_TOKEN_B}"


def test_a_refresh_that_keeps_a_token_fails_reporting_not_rotated(tmp_path: Path) -> None:
    run = run_offline(
        scenario=refresh_unchanged.__name__,
        selection=REFRESH,
        plugins=[refresh_unchanged.__name__],
        tmp_path=tmp_path,
    )

    assert run.exit_code == 1, run.output
    lines = run.output.splitlines()
    assert "refresh: pair not rotated" in lines
    assert "refresh: Failed no status" in lines
    assert "refresh: pair rotated" not in lines
    assert requests_without_query(run) == [CHECK, TOKEN, USER_READ]
    assert planted_in(run, refresh_unchanged.PLANTED) == []


def test_a_refused_refresh_stops_the_run_with_the_setup_message(tmp_path: Path) -> None:
    run = run_offline(
        scenario=refresh_refused.__name__,
        selection=REFRESH,
        plugins=[refresh_refused.__name__],
        tmp_path=tmp_path,
    )

    assert run.exit_code == STOP_RETURNCODE, run.output
    assert SETUP_MESSAGE in run.output
    assert "refresh: pair" not in run.output
    assert requests_without_query(run) == [CHECK, TOKEN]
    assert planted_in(run, refresh_refused.PLANTED) == []
