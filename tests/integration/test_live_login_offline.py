"""The live login on the real ``login()``: it logs in from the stored session or stops.

Each test drives ``log_in`` on a logged-out client storing in a temporary directory, its
requests answered by the suite mock, from a synthetic session file the store's own
``encode`` wrote. The stop must come before any request after the refresh grant, so a change
in the login's order that would send a full login fails here.
"""

import builtins
import getpass
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx2
import pytest

from greenrobin_stocks import Client, GreenrobinStocksError, RequestRefusedError
from greenrobin_stocks._core import set_clock
from greenrobin_stocks._sessions import store, wire
from greenrobin_stocks._sessions.state import LoginKind, SessionRecord, SessionState
from tests.conftest import HttpMock
from tests.harness import FakeClock
from tests.integration.live_login import (
    SETUP_COMMAND,
    SETUP_MESSAGE,
    SessionStop,
    live_client,
    log_in,
)
from tests.integration.offline import SCENARIO_ENV, planted_record, stored_session_client
from tests.integration.setup_session import default_session_file

pytestmark = pytest.mark.unit

PLANTED_ACCESS_TOKEN = "acc-Rn4Qe7"  # noqa: S105 -- synthetic
PLANTED_REFRESH_TOKEN = "ref-Gx8Tb2"  # noqa: S105 -- synthetic
PLANTED_DEVICE_TOKEN = "dev-Kc5Hw9"  # noqa: S105 -- synthetic
NEW_ACCESS_TOKEN = "acc-Wp3Lm6"  # noqa: S105 -- synthetic
NEW_REFRESH_TOKEN = "ref-Fz7Da1"  # noqa: S105 -- synthetic

CHECK = ("GET", wire.CHECK_URL)
TOKEN = ("POST", wire.TOKEN_URL)


def record(
    *,
    access_token: str | None = PLANTED_ACCESS_TOKEN,
    refresh_token: str | None = PLANTED_REFRESH_TOKEN,
    device_token: str | None = PLANTED_DEVICE_TOKEN,
) -> SessionRecord:
    return planted_record(access_token, refresh_token, device_token)


def write_session(path: Path, data: SessionRecord | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else store.encode(data))


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "tokens"


@pytest.fixture
def client(http: HttpMock, session_dir: Path) -> Iterator[Client]:
    http_client = httpx2.Client(
        transport=httpx2.MockTransport(http.handle), follow_redirects=True, timeout=None
    )
    built = Client(session_path=session_dir, http_client=http_client)
    set_clock(built._state, FakeClock())
    try:
        yield built
    finally:
        http_client.close()


def sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(c.request.method, str(c.request.url).split("?")[0]) for c in http.calls]


def accept_check(http: HttpMock) -> None:
    http.get(wire.CHECK_URL, query=wire.CHECK_PARAMS, json={"next": None, "results": []})


def refuse_check(http: HttpMock) -> None:
    http.get(wire.CHECK_URL, status=401, json={"detail": "synthetic refusal"})


def refuse_refresh(http: HttpMock) -> None:
    http.post(wire.TOKEN_URL, status=400, json={"error": "invalid_grant"})


def assert_prompts_restored(saved: tuple[object, object]) -> None:
    assert (builtins.input, getpass.getpass) == saved


def prompts() -> tuple[object, object]:
    return builtins.input, getpass.getpass


def test_live_clients_default_location_is_the_temporary_home_on_every_platform() -> None:
    # live_client() stores under Path.home(), which Windows reads from USERPROFILE.
    assert os.environ["USERPROFILE"] == os.environ["HOME"]


@pytest.mark.parametrize(
    ("stored", "answers", "expected_calls"),
    [
        pytest.param(None, (), [], id="absent"),
        pytest.param(b"{not json", (), [], id="unusable"),
        pytest.param(record(), (refuse_check, refuse_refresh), [CHECK, TOKEN], id="refused"),
        pytest.param(
            record(access_token=None), (refuse_refresh,), [TOKEN], id="refresh-only-refused"
        ),
        pytest.param(record(refresh_token=None), (accept_check,), [CHECK], id="no-refresh-token"),
        pytest.param(record(device_token=None), (accept_check,), [CHECK], id="no-device-token"),
    ],
)
def test_a_session_that_cant_be_renewed_stops(
    client: Client,
    http: HttpMock,
    stored: SessionRecord | bytes | None,
    answers: tuple[Callable[[HttpMock], None], ...],
    expected_calls: list[tuple[str, str]],
) -> None:
    if stored is not None:
        write_session(client._state.get(SessionState).settings.session_file, stored)
    for answer in answers:
        answer(http)
    saved = prompts()

    # WHEN / THEN
    with pytest.raises(SessionStop) as stop:
        log_in(client)

    assert str(stop.value) == SETUP_MESSAGE
    assert sent(http) == expected_calls
    assert_prompts_restored(saved)


def test_an_accepted_session_logs_in_with_the_check_only(
    client: Client, http: HttpMock, session_dir: Path
) -> None:
    write_session(session_dir / "robinhood.session.json", record())
    accept_check(http)
    saved = prompts()

    log_in(client)

    state = client.get_login_state()
    assert (state.logged_in, state.kind) == (True, LoginKind.STORED_SESSION)
    assert sent(http) == [CHECK]
    assert_prompts_restored(saved)


def test_a_session_renewed_at_login_logs_in(
    client: Client, http: HttpMock, session_dir: Path
) -> None:
    write_session(session_dir / "robinhood.session.json", record())
    refuse_check(http)
    http.post(
        wire.TOKEN_URL,
        json={
            "access_token": NEW_ACCESS_TOKEN,
            "refresh_token": NEW_REFRESH_TOKEN,
            "token_type": "Bearer",
            "expires_in": 86400,
            "scope": "internal",
        },
    )

    log_in(client)

    assert client.get_login_state().logged_in
    assert sent(http) == [CHECK, TOKEN]


def test_another_login_failure_propagates(
    client: Client, http: HttpMock, session_dir: Path
) -> None:
    write_session(session_dir / "robinhood.session.json", record())
    http.get(wire.CHECK_URL, status=500, json={"detail": "synthetic outage"})
    saved = prompts()

    with pytest.raises(RequestRefusedError) as raised:
        log_in(client)

    assert raised.value.status == 500
    assert not isinstance(raised.value, SessionStop)
    assert sent(http) == [CHECK]
    assert_prompts_restored(saved)


def test_session_stop_is_the_suites_own_with_the_setup_message() -> None:
    assert not issubclass(SessionStop, GreenrobinStocksError)
    assert SETUP_COMMAND in SETUP_MESSAGE
    assert str(SessionStop()) == SETUP_MESSAGE


def test_live_client_stops_with_no_stored_session(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed: list[Client] = []
    original_close = Client.close

    def spy_close(self: Client) -> None:
        closed.append(self)
        original_close(self)

    monkeypatch.setattr(Client, "close", spy_close)

    with pytest.raises(SessionStop):
        live_client()

    assert http.calls == []
    assert len(closed) == 1


def test_live_client_logs_in_from_the_default_session_file(http: HttpMock) -> None:
    write_session(default_session_file(), record())
    accept_check(http)

    with live_client() as client:
        state = client.get_login_state()

    assert (state.logged_in, state.session_file) == (True, default_session_file())
    assert sent(http) == [CHECK]


def test_a_stored_session_client_outside_an_offline_child_run_stores_nothing(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(SCENARIO_ENV, raising=False)

    with pytest.raises(RuntimeError, match=SCENARIO_ENV):
        stored_session_client(http, record())

    assert not default_session_file().exists()
    assert http.calls == []
