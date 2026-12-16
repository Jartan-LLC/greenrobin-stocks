"""No ``refresh_token()`` path puts a token or the device token in a record or message.

Each path runs inside the leak check, planted with the stored and the renewed tokens and the
device token, on both clients: renewed, refused, timed out, without a new pair, without a
device token, answered 429, with storing off, with no session, and taking a pair another
sharer saved. A raising path pairs ``pytest.raises`` outside the check, so the check reads
the exception and its cause chain as it leaves the block.
"""

from pathlib import Path
from typing import Any, cast

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    FullLoginRequiredError,
    LoginRequiredError,
    RetryLaterError,
)
from tests.conftest import HttpMock
from tests.harness import FakeClock, build_client
from tests.request.leak_check import leak_check
from tests.sessions import renewal_support, support
from tests.sessions.cross_process import INITIAL_PAIR, TokenEndpoint, rotated_pair
from tests.sessions.renewal_support import PLANTED, GuardedClient, refresh_answer
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
)

pytestmark = pytest.mark.unit

LIFETIME = 3600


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


def log_in(client: GuardedClient, *, device_token: str | None = PLANTED_DEVICE_TOKEN) -> None:
    client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=device_token,
    )


def test_a_refresh_leaks_nothing(client: GuardedClient, http: HttpMock) -> None:
    log_in(client)
    http.post(TOKEN_URL, json=refresh_answer())

    with leak_check(*PLANTED) as check:
        client.refresh_token()

    assert check.records


@pytest.mark.parametrize("settings", [{"store_session": False}])
def test_a_refresh_with_storing_off_leaks_nothing(client: GuardedClient, http: HttpMock) -> None:
    log_in(client)
    http.post(TOKEN_URL, json=refresh_answer())

    with leak_check(*PLANTED) as check:
        client.refresh_token()

    assert check.records


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 400, "json": {"error": "invalid_grant", "refresh_token": PLANTED_REFRESH_TOKEN}},
        {"body": httpx2.ReadTimeout(f"synthetic {PLANTED_REFRESH_TOKEN}")},
        {"json": {"refresh_token": PLANTED_REFRESH_TOKEN, "token_type": "Bearer"}},
    ],
    ids=["refused", "timeout", "pairless"],
)
def test_a_failed_refresh_leaks_nothing(
    client: GuardedClient, http: HttpMock, reply: dict[str, Any]
) -> None:
    log_in(client)
    http.post(TOKEN_URL, **reply)

    with pytest.raises(FullLoginRequiredError), leak_check(*PLANTED):
        client.refresh_token()


def test_a_session_without_a_device_token_leaks_nothing(client: GuardedClient) -> None:
    log_in(client, device_token=None)

    with pytest.raises(FullLoginRequiredError), leak_check(*PLANTED):
        client.refresh_token()


def test_a_refresh_answered_429_leaks_nothing(client: GuardedClient, http: HttpMock) -> None:
    log_in(client)
    http.post(TOKEN_URL, status=429, json={"refresh_token": PLANTED_REFRESH_TOKEN})

    with pytest.raises(RetryLaterError), leak_check(*PLANTED):
        client.refresh_token()


def test_a_client_with_no_session_leaks_nothing(client: GuardedClient) -> None:
    with pytest.raises(LoginRequiredError) as excinfo, leak_check(*PLANTED):
        client.refresh_token()

    assert type(excinfo.value) is LoginRequiredError


def test_taking_a_pair_another_sharer_saved_leaks_nothing(
    session_dir: Path, session_file: Path
) -> None:
    # GIVEN two sharers of one file on one clock that doesn't move, so A's renewed pair is
    # issued at B's start and B takes it, as a call waiting on A's renewal does
    clock = FakeClock()
    support.write_session_file(
        session_file, support.saved_record(issued_at=clock.now(), expires_in=LIFETIME)
    )
    endpoint = TokenEndpoint()
    cls = renewal_support.bound_clients(session_path=session_dir)[0]
    first, second = (
        build_client(cls, handler=endpoint.handle, logged_in=False, clock=clock) for _ in range(2)
    )
    first.login()
    second.login()
    planted = (*INITIAL_PAIR, *rotated_pair(1), PLANTED_DEVICE_TOKEN)

    # WHEN A renews and B takes its pair, inside the leak check
    with leak_check(*planted) as check:
        first.refresh_token()
        second.refresh_token()

    # THEN no record holds a planted value, and the rotation and the adoption were captured
    messages = [record.getMessage() for record in check.records]
    assert any("rotated" in message for message in messages)
    assert any("another sharer saved" in message for message in messages)
    assert endpoint.counts().refreshes == 1
    for sharer in (first, second):
        cast("httpx2.Client", sharer._state.http).close()
