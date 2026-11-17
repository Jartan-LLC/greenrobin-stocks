"""AC-002-4: no record and no exception message of a stored-session or token login holds a token.

Each path runs inside the leak check on both clients, with the planted access, refresh and
device tokens; the ``Authorization`` value holds the planted access token, so the check
covers it too. The session file holds the planted tokens.
"""

from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginKind, RequestRefusedError
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check
from tests.sessions import support
from tests.sessions.support import (
    CHECK_URL,
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    GuardedClient,
)

pytestmark = pytest.mark.unit

PLANTED = (PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN, PLANTED_DEVICE_TOKEN)


@pytest.fixture
def session_file(tmp_path: Path) -> Path:
    return tmp_path / "sessions" / "robinhood.session.json"


@pytest.fixture
def harness_clients(session_file: Path) -> tuple[type[Client], type[AsyncClient]]:
    return support.clients_with(session_path=session_file.parent)


def write_saved_file(session_file: Path) -> None:
    support.write_session_file(session_file, support.saved_record())


@pytest.mark.parametrize(
    "write_file",
    [write_saved_file, support.write_legacy_session_file],
    ids=["4.0.0-file", "3.4.16-file"],
)
def test_a_stored_session_login_and_its_logout_leak_nothing(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, write_file: Any
) -> None:
    write_file(session_file)
    support.accept_check(http)

    with leak_check(*PLANTED) as check:
        logged_out_client.login()
        check.inspect(logged_out_client.get_login_state())
        logged_out_client.logout()

    assert check.records
    assert not logged_out_client.get_login_state().logged_in


def test_a_failed_stored_session_check_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    write_saved_file(session_file)
    http.get(CHECK_URL, status=500, json={"detail": "synthetic: server error"})

    with pytest.raises(RequestRefusedError), leak_check(*PLANTED):
        logged_out_client.login()


@pytest.mark.parametrize(
    "tokens",
    [
        {"access_token": PLANTED_ACCESS_TOKEN},
        {"refresh_token": PLANTED_REFRESH_TOKEN},
        {"refresh_token": PLANTED_REFRESH_TOKEN, "device_token": PLANTED_DEVICE_TOKEN},
        {
            "access_token": PLANTED_ACCESS_TOKEN,
            "refresh_token": PLANTED_REFRESH_TOKEN,
            "device_token": PLANTED_DEVICE_TOKEN,
        },
    ],
    ids=["access", "refresh", "refresh-and-device", "all"],
)
def test_each_token_login_and_its_logout_leak_nothing(
    logged_out_client: GuardedClient, http: HttpMock, tokens: dict[str, str]
) -> None:
    with leak_check(*PLANTED) as check:
        logged_out_client.login_with_tokens(**tokens)
        check.inspect(logged_out_client.get_login_state())
        logged_out_client.logout()

    assert http.calls == []
    assert logged_out_client.get_login_state().kind is None


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"device_token": PLANTED_DEVICE_TOKEN}, ValueError),
        ({"refresh_token": PLANTED_REFRESH_TOKEN.encode()}, TypeError),
        ({"access_token": PLANTED_ACCESS_TOKEN, "token_type": ""}, ValueError),
    ],
    ids=["no-token", "wrong-type", "empty-type"],
)
def test_a_refused_token_login_leaks_nothing(
    logged_out_client: GuardedClient, arguments: dict[str, Any], error: type[Exception]
) -> None:
    with pytest.raises(error), leak_check(*PLANTED):
        logged_out_client.login_with_tokens(**arguments)


def test_a_token_login_s_file_logs_another_client_in_without_leaking(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    support.accept_check(http)

    with leak_check(*PLANTED) as check:
        logged_out_client.login()

    assert check.records
    assert logged_out_client.get_login_state().kind is LoginKind.STORED_SESSION
