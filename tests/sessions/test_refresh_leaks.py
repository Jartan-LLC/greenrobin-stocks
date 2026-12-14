"""No refresh path puts a token or the device token in a record or a message.

Each path runs inside the leak check, planted with the stored and the renewed tokens and the
device token, on both clients: the refreshes at ``login``'s refused point (renewed, refused,
timed out, malformed, no device token, retry later), and at routine level the renewals with
storing off and with a failed save.
"""

from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, RetryLaterError
from greenrobin_stocks._sessions.renewal import renew
from greenrobin_stocks._sessions.state import SessionState, Trigger
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import PLANTED, GuardedClient, refresh_answer
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
    token_answer,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def settings(session_dir: Path) -> dict[str, Any]:
    return {"session_path": session_dir}


@pytest.fixture
def harness_clients(settings: dict[str, Any]) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(**settings)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def test_a_refresh_at_login_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_session_file(session_file, support.saved_record())
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())

    with leak_check(*PLANTED) as check:
        logged_out_client.login()

    assert check.records


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 400, "json": {"error": "invalid_grant", "refresh_token": PLANTED_REFRESH_TOKEN}},
        {"body": httpx2.ReadTimeout(f"synthetic {PLANTED_REFRESH_TOKEN}")},
        {"json": {"refresh_token": PLANTED_REFRESH_TOKEN, "token_type": "Bearer"}},
    ],
    ids=["refused", "timeout", "malformed"],
)
def test_a_failed_refresh_and_its_full_login_leak_nothing(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, reply: dict[str, Any]
) -> None:
    support.write_session_file(session_file, support.saved_record(username=USERNAME))
    support.refuse_check(http)
    http.post(TOKEN_URL, **reply)
    http.post(TOKEN_URL, json=token_answer())

    with leak_check(*PLANTED, PLANTED_PASSWORD) as check:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert check.records


def test_a_stored_session_without_a_device_token_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_session_file(
        session_file,
        replace(
            renewal_support.pair_record(
                PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN, device_token=None
            ),
            username=USERNAME,
        ),
    )
    support.refuse_check(http)
    http.post(TOKEN_URL, json=token_answer())

    with leak_check(*PLANTED, PLANTED_PASSWORD) as check:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert check.records


def test_a_refresh_answered_429_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.write_session_file(session_file, support.saved_record())
    support.refuse_check(http)
    http.post(TOKEN_URL, status=429, json={"detail": "synthetic", "token": PLANTED_ACCESS_TOKEN})

    with pytest.raises(RetryLaterError), leak_check(*PLANTED):
        logged_out_client.login()


def renew_current(client: GuardedClient) -> None:
    current = client._state.get(SessionState).current
    assert current is not None
    support.run_on(client, lambda state: renew(state, current.record, Trigger.REFRESH_TOKEN))


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_a_renewal_with_storing_off_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    http.post(TOKEN_URL, json=refresh_answer())

    with leak_check(*PLANTED) as check:
        renew_current(logged_out_client)

    assert check.records


def test_a_renewal_whose_save_fails_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    http.post(TOKEN_URL, json=refresh_answer())

    def unwritable(path: Path, data: bytes) -> None:
        raise OSError(f"synthetic: {data!r}")

    monkeypatch.setattr("greenrobin_stocks._sessions.store.write_private", unwritable)

    with leak_check(*PLANTED) as check:
        renew_current(logged_out_client)

    assert any(record.levelname == "WARNING" for record in check.records)
