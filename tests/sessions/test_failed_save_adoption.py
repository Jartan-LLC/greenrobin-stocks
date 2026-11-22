"""After a save that failed, a client never takes back the older pair the session file still holds.

The store's private write is patched to raise ``OSError`` once the client is logged in, so
the file keeps a pair the client has moved on from. Each case then calls ``refresh_token()``,
which adopts a pair the file holds only when it is new to the client, and checks which
refresh token each refresh sent. Each case runs on a ``Client`` and on an ``AsyncClient``.
Every token is synthetic (``support``, ``renewal_support``).
"""

from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._sessions import store
from greenrobin_stocks._sessions.state import Session, SessionState
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    GuardedClient,
    refresh_answer,
)
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_GR_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
)

pytestmark = pytest.mark.unit

# The pair a full login gives, and the pairs of two further refreshes.
LOGIN_ACCESS_TOKEN = "acc-Fl6Wn3"  # noqa: S105 -- synthetic
LOGIN_REFRESH_TOKEN = "ref-Fl2Tz8"  # noqa: S105 -- synthetic
SECOND_ACCESS_TOKEN = "acc-Sc5Bv1"  # noqa: S105 -- synthetic
SECOND_REFRESH_TOKEN = "ref-Sc9Gm4"  # noqa: S105 -- synthetic
THIRD_ACCESS_TOKEN = "acc-Th3Yp7"  # noqa: S105 -- synthetic
THIRD_REFRESH_TOKEN = "ref-Th8Ck2"  # noqa: S105 -- synthetic


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=session_dir)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def fail_private_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(path: Path, data: bytes) -> None:
        raise OSError(28, "synthetic: no space left on device")

    monkeypatch.setattr(store, "write_private", refuse)


def refresh_tokens_sent(http: HttpMock) -> list[Any]:
    return [body["refresh_token"] for body in renewal_support.refresh_posts(http.calls)]


def session(harness_run: HarnessRun) -> Session:
    current = harness_run.client._state.get(SessionState).current
    assert current is not None
    return current


def test_a_full_login_whose_save_failed_never_takes_back_the_refused_stored_pair(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a stored session Robinhood refuses and can't refresh, so login() goes on to a
    # full login, whose new pair can't be saved: the file keeps the refused pair
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    before = session_file.read_bytes()
    support.refuse_check(http)
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    http.post(
        TOKEN_URL,
        json=support.token_answer(
            access_token=LOGIN_ACCESS_TOKEN, refresh_token=LOGIN_REFRESH_TOKEN
        ),
    )
    http.post(TOKEN_URL, json=refresh_answer())
    fail_private_writes(monkeypatch)
    logged_out_client.login(USERNAME, PLANTED_PASSWORD, gr_token=PLANTED_GR_TOKEN)
    assert session(harness_run).record.access_token == LOGIN_ACCESS_TOKEN

    # WHEN the session is next renewed
    logged_out_client.refresh_token()

    # THEN it refreshed the full login's pair, not the file's refused one, and holds the new pair
    assert refresh_tokens_sent(http) == [PLANTED_REFRESH_TOKEN, LOGIN_REFRESH_TOKEN]
    assert session(harness_run).record.access_token == NEW_ACCESS_TOKEN
    assert harness_run.client._state.headers().get("Authorization") == f"Bearer {NEW_ACCESS_TOKEN}"
    assert session_file.read_bytes() == before


def test_two_failed_renewal_saves_in_a_row_never_take_back_the_pair_the_file_holds(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a client logged in from tokens it saved, then a file that can't be written
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    before = session_file.read_bytes()
    fail_private_writes(monkeypatch)
    for access_token, refresh_token in (
        (NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN),
        (SECOND_ACCESS_TOKEN, SECOND_REFRESH_TOKEN),
        (THIRD_ACCESS_TOKEN, THIRD_REFRESH_TOKEN),
    ):
        http.post(
            TOKEN_URL, json=refresh_answer(access_token=access_token, refresh_token=refresh_token)
        )

    # WHEN the session is renewed three times, each save failing
    for _ in range(3):
        logged_out_client.refresh_token()

    # THEN each refresh sent the pair the one before it gave, never the file's older pair
    assert refresh_tokens_sent(http) == [
        PLANTED_REFRESH_TOKEN,
        NEW_REFRESH_TOKEN,
        SECOND_REFRESH_TOKEN,
    ]
    assert session(harness_run).record.access_token == THIRD_ACCESS_TOKEN
    assert session_file.read_bytes() == before
