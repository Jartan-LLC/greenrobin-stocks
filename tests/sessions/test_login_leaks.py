"""No record, exception message or repr of a login or a logout holds a credential.

Each path runs inside the leak check on both clients, with the planted password, access and
refresh tokens, device token and SMS code; the device token is planted by replacing the
login's generator. The ``Authorization`` value holds the planted access token, so the check
covers it too.
"""

from pathlib import Path

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    LoginKind,
    RequestRefusedError,
    VerificationTimeoutError,
)
from greenrobin_stocks._sessions import login as login_module
from greenrobin_stocks._sessions import wire
from greenrobin_stocks._sessions.state import Session
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check
from tests.sessions import support
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_GR_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    PLANTED_SMS_CODE,
    TOKEN_URL,
    USERNAME,
    GuardedClient,
    token_answer,
    workflow_refusal,
)

pytestmark = pytest.mark.unit

PLANTED = (
    PLANTED_PASSWORD,
    PLANTED_ACCESS_TOKEN,
    PLANTED_REFRESH_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_SMS_CODE,
)


@pytest.fixture
def harness_clients(tmp_path: Path) -> tuple[type[Client], type[AsyncClient]]:
    return support.clients_with(session_path=tmp_path / "sessions")


@pytest.fixture(autouse=True)
def _planted_device_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(login_module, "new_device_token", lambda: PLANTED_DEVICE_TOKEN)


def test_a_login_by_app_approval_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    support.register_verified_login(http, support.register_approval_flow)

    with leak_check(*PLANTED) as check:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert any(r.name == login_module.__name__ for r in check.records)
    assert logged_out_client.get_login_state().logged_in


def test_a_login_by_sms_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    support.register_verified_login(http, support.register_sms_flow)
    support.answer_prompts(monkeypatch)

    with leak_check(*PLANTED):
        logged_out_client.login(force_sms=True)

    assert logged_out_client.get_login_state().logged_in


def test_a_refused_login_leaks_nothing(logged_out_client: GuardedClient, http: HttpMock) -> None:
    http.post(TOKEN_URL, status=400, json={"detail": "synthetic bad credentials"})

    with pytest.raises(RequestRefusedError), leak_check(*PLANTED):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)


def test_a_timed_out_login_leaks_nothing(logged_out_client: GuardedClient, http: HttpMock) -> None:
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    support.register_approval_flow(http)
    http.post(TOKEN_URL, status=403, json=workflow_refusal())

    with pytest.raises(VerificationTimeoutError), leak_check(*PLANTED):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)


def test_a_logout_leaks_nothing(logged_out_client: GuardedClient, http: HttpMock) -> None:
    http.post(TOKEN_URL, json=token_answer())

    with leak_check(*PLANTED) as check:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)
        logged_out_client.logout()
        check.inspect(logged_out_client.get_login_state())

    assert not logged_out_client.get_login_state().logged_in


# No value holding a credential prints it


def test_the_repr_of_every_value_holding_a_credential_shows_none() -> None:
    record = support.saved_record(username=USERNAME)
    values = [
        record,
        Session(record, LoginKind.STORED_SESSION, None, dead=record, synced=record),
        wire.LoginRequest(
            username=USERNAME,
            password=PLANTED_PASSWORD,
            device_token=PLANTED_DEVICE_TOKEN,
            request_id="synthetic-request",
            expires_in=86400,
            scope="internal",
            gr_token=PLANTED_GR_TOKEN,
            force_sms=False,
        ),
        login_module.LoginOptions(
            username=USERNAME,
            password=PLANTED_PASSWORD,
            gr_token=PLANTED_GR_TOKEN,
            force_sms=False,
        ),
    ]
    # The username too: it is half of the account's credentials.
    planted = (*PLANTED, PLANTED_GR_TOKEN, USERNAME)

    for value in values:
        assert not [token for token in planted if token in repr(value)], repr(value)
