"""The session setup, driven offline: a full login from a given ``.env`` replaces the session file.

``run_setup`` runs here only with collaborators the tests build: a ``.env`` under
``tmp_path``, a default session file under the root isolation's temporary home, and clients on
the suite mock. ``main`` is only checked for what it passes, with ``run_setup`` replaced.
"""

import io
import logging
import sys
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._core import set_clock
from greenrobin_stocks._sessions import store, wire
from greenrobin_stocks._sessions.state import SessionRecord, SessionState
from tests.conftest import HttpMock, posts
from tests.harness import FakeClock
from tests.integration import setup_session
from tests.integration.live_login import log_in
from tests.integration.offline import planted_record
from tests.integration.setup_session import (
    CHECKOUT_ROOT,
    ENV_VARIABLES,
    SETUP_COMMAND,
    STORED_LINE,
    run_setup,
)

pytestmark = pytest.mark.unit

PLANTED_USERNAME = "user-Dq6Ys3"
PLANTED_PASSWORD = "pwd-Nb9Cv4"  # noqa: S105 -- synthetic
PLANTED_ACCESS_TOKEN = "acc-Jh2Uo8"  # noqa: S105 -- synthetic
PLANTED_REFRESH_TOKEN = "ref-Se5Ix7"  # noqa: S105 -- synthetic
PLANTED_DEVICE_TOKEN = "dev-Ma1Rz6"  # noqa: S105 -- synthetic
PLANTED_BODY = "body-Wt3Ek9"
OLD_ACCESS_TOKEN = "acc-Lo4Pf2"  # noqa: S105 -- synthetic
OLD_REFRESH_TOKEN = "ref-Ci6Vn3"  # noqa: S105 -- synthetic
RAW_PASSWORD = "pw-${ROBINHOOD_USERNAME}"  # noqa: S105 -- synthetic, never interpolated
ENV_TEMPLATE = CHECKOUT_ROOT / ".env.example"


@pytest.fixture
def session_file() -> Path:
    return Path.home() / ".tokens" / "robinhood.session.json"


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "checkout" / ".env"
    path.parent.mkdir()
    path.write_text(
        f"ROBINHOOD_USERNAME={PLANTED_USERNAME}\nROBINHOOD_PASSWORD={PLANTED_PASSWORD}\n",
        encoding="utf-8",
    )
    return path


class MockClients:
    """The setup's client factory: logged-out clients on the suite mock, each on a fake clock."""

    def __init__(self, http: HttpMock) -> None:
        self.http = http
        self.paths: list[Path] = []
        self._opened: list[httpx2.Client] = []

    def __call__(self, path: Path) -> Client:
        self.paths.append(path)
        http_client = httpx2.Client(
            transport=httpx2.MockTransport(self.http.handle), follow_redirects=True, timeout=None
        )
        self._opened.append(http_client)
        client = Client(session_path=path, http_client=http_client)
        set_clock(client._state, FakeClock())
        return client

    def close(self) -> None:
        for http_client in self._opened:
            http_client.close()


@pytest.fixture
def clients(http: HttpMock) -> Iterator[MockClients]:
    factory = MockClients(http)
    try:
        yield factory
    finally:
        factory.close()


def stored_record(
    *, refresh_token: str | None, device_token: str | None = PLANTED_DEVICE_TOKEN
) -> SessionRecord:
    return planted_record(OLD_ACCESS_TOKEN, refresh_token, device_token)


def accept_login(http: HttpMock) -> None:
    http.post(
        wire.TOKEN_URL,
        json={
            "access_token": PLANTED_ACCESS_TOKEN,
            "refresh_token": PLANTED_REFRESH_TOKEN,
            "token_type": "Bearer",
            "expires_in": 86400,
            "scope": "internal",
        },
    )


def setup_dirs(session_file: Path) -> list[Path]:
    return sorted(session_file.parent.glob(".setup-*"))


def warnings_text(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING)


@pytest.mark.parametrize(
    "stored",
    [
        pytest.param(store.encode(stored_record(refresh_token=None)), id="access-only"),
        pytest.param(
            store.encode(stored_record(refresh_token=OLD_REFRESH_TOKEN, device_token=None)),
            id="no-device",
        ),
        pytest.param(None, id="absent"),
        pytest.param(b"\x00not a session", id="unusable"),
    ],
)
def test_setup_replaces_the_session_with_a_full_login(
    clients: MockClients,
    env_file: Path,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    stored: bytes | None,
) -> None:
    if stored is not None:
        session_file.parent.mkdir(parents=True)
        session_file.write_bytes(stored)
    http = clients.http
    accept_login(http)
    out = io.StringIO()
    caplog.set_level(logging.WARNING)

    code = run_setup(env_file, session_file, clients, out)

    # THEN: one full login with the .env's values, nothing reused from the old file
    assert (code, out.getvalue()) == (0, f"{STORED_LINE}\n")
    assert [(method, url) for method, url, _ in posts(http)] == [("POST", wire.TOKEN_URL)]
    assert len(http.calls) == 1
    body = posts(http)[0][2]
    assert (body["username"], body["password"]) == (PLANTED_USERNAME, PLANTED_PASSWORD)
    new = store.decode(session_file.read_bytes())
    assert new is not None
    assert (new.access_token, new.refresh_token) == (PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN)
    assert new.device_token
    assert setup_dirs(session_file) == []
    assert clients.paths[0].parent == session_file.parent

    # AND: the setup printed and logged none of it
    shown = out.getvalue() + warnings_text(caplog)
    planted = (PLANTED_USERNAME, PLANTED_PASSWORD, PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN)
    assert [v for v in (*planted, new.device_token) if v in shown] == []

    # AND: the live login then accepts the stored session
    http.reset()
    http.get(wire.CHECK_URL, query=wire.CHECK_PARAMS, json={"next": None, "results": []})
    with Client(session_path=session_file.parent) as live:
        log_in(live)
        assert live.get_login_state().logged_in


@pytest.mark.parametrize("existing", [True, False], ids=["existing-file", "no-file"])
def test_a_failed_login_leaves_the_session_file_as_it_was(
    clients: MockClients,
    env_file: Path,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    existing: bool,
) -> None:
    before = store.encode(stored_record(refresh_token=None))
    if existing:
        session_file.parent.mkdir(parents=True)
        session_file.write_bytes(before)
    clients.http.post(wire.TOKEN_URL, status=400, json={"detail": PLANTED_BODY})
    out = io.StringIO()
    caplog.set_level(logging.WARNING)

    code = run_setup(env_file, session_file, clients, out)

    assert (code, out.getvalue()) == (1, "login: RequestRefusedError 400\n")
    if existing:
        assert session_file.read_bytes() == before
    else:
        assert not session_file.exists()
    assert setup_dirs(session_file) == []
    shown = out.getvalue() + warnings_text(caplog)
    planted = (PLANTED_USERNAME, PLANTED_PASSWORD, PLANTED_BODY, OLD_ACCESS_TOKEN)
    assert [v for v in planted if v in shown] == []


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        (f"ROBINHOOD_USERNAME={PLANTED_USERNAME}\n", "ROBINHOOD_PASSWORD"),
        (f"ROBINHOOD_PASSWORD={PLANTED_PASSWORD}\n", "ROBINHOOD_USERNAME"),
        (
            f"ROBINHOOD_USERNAME={PLANTED_USERNAME}\nROBINHOOD_PASSWORD=\n",
            "ROBINHOOD_PASSWORD",
        ),
        ("", "ROBINHOOD_USERNAME, ROBINHOOD_PASSWORD"),
    ],
)
def test_a_missing_variable_sends_nothing_and_writes_nothing(
    clients: MockClients,
    tmp_path: Path,
    session_file: Path,
    text: str,
    missing: str,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(text, encoding="utf-8")
    out = io.StringIO()

    code = run_setup(env_file, session_file, clients, out)

    assert (code, out.getvalue()) == (1, f"missing in .env: {missing}\n")
    assert clients.http.calls == []
    assert clients.paths == []
    assert not session_file.parent.exists()


@pytest.mark.skipif(not ENV_TEMPLATE.is_file(), reason="the sdist ships no .env.example")
def test_the_env_template_holds_no_values_so_an_unedited_copy_sends_nothing(
    clients: MockClients, session_file: Path
) -> None:
    lines = ENV_TEMPLATE.read_text(encoding="utf-8").splitlines()
    assignments = [line for line in lines if line.strip() and not line.lstrip().startswith("#")]
    assert [line for line in assignments if line.partition("=")[2].strip().strip("'\"")] == []
    out = io.StringIO()

    code = run_setup(ENV_TEMPLATE, session_file, clients, out)

    assert (code, out.getvalue()) == (1, f"missing in .env: {', '.join(ENV_VARIABLES)}\n")
    assert clients.http.calls == []


def test_only_the_given_env_file_is_read(
    http: HttpMock, clients: MockClients, tmp_path: Path, session_file: Path
) -> None:
    (tmp_path / ".env").write_text(
        f"ROBINHOOD_USERNAME={PLANTED_USERNAME}\nROBINHOOD_PASSWORD={PLANTED_PASSWORD}\n",
        encoding="utf-8",
    )
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    out = io.StringIO()

    code = run_setup(checkout / ".env", session_file, clients, out)

    assert (code, out.getvalue()) == (1, f"missing in .env: {', '.join(ENV_VARIABLES)}\n")
    assert http.calls == []


def test_env_values_are_taken_as_written(
    http: HttpMock, clients: MockClients, tmp_path: Path, session_file: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"ROBINHOOD_USERNAME={PLANTED_USERNAME}\nROBINHOOD_PASSWORD={RAW_PASSWORD}\n",
        encoding="utf-8",
    )
    accept_login(http)

    assert run_setup(env_file, session_file, clients, io.StringIO()) == 0

    assert posts(http)[0][2]["password"] == RAW_PASSWORD


def test_main_passes_the_checkout_env_and_the_default_session_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[object, ...]] = []

    def fake_run_setup(*args: object) -> int:
        seen.append(args)
        return 7

    monkeypatch.setattr(setup_session, "run_setup", fake_run_setup)

    assert setup_session.main() == 7

    [(env_file, session_file, make_client, out)] = seen
    assert env_file == CHECKOUT_ROOT / ".env"
    assert session_file == Path.home() / ".tokens" / "robinhood.session.json"
    assert out is sys.stdout
    assert callable(make_client)
    built = make_client(tmp_path)
    assert isinstance(built, Client)
    with built:
        settings = built._state.get(SessionState).settings
    assert settings.session_file == tmp_path / "robinhood.session.json"


def test_checkout_root_and_command_name_this_module() -> None:
    assert (CHECKOUT_ROOT / "tests" / "integration" / "setup_session.py").is_file()
    assert f"python -m {setup_session.__name__}" == SETUP_COMMAND
