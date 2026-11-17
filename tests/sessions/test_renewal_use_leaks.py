"""AC-002-6: no renewal during use puts a token or the device token in a record or a message.

Each path runs inside the leak check, planted with the stored and the renewed tokens and the
device token, on both clients and by both triggers (before the request by the clock, after a
401): renewed, refused with a body quoting the refresh token, timed out with an exception text
quoting it, retry later; and a session that can't be refreshed, and a later call on a dead pair.
"""

from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, FullLoginRequiredError, RetryLaterError
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.leak_check import leak_check
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import PLANTED, SAMPLE_URL, GuardedClient, refresh_answer
from tests.sessions.support import PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN, TOKEN_URL

pytestmark = pytest.mark.unit

LIFETIME = 3600
TRIGGERS = pytest.mark.parametrize("trigger", ["before-request", "after-401"])


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=session_dir)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def need_a_renewal(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_dir: Path, trigger: str
) -> None:
    support.write_session_file(
        session_dir / "robinhood.session.json",
        support.saved_record(issued_at=harness_run.clock.now(), expires_in=LIFETIME),
    )
    support.accept_check(http)
    client.login()
    http.reset()
    if trigger == "before-request":
        harness_run.clock.sleep(LIFETIME + 1)
    else:
        http.get(SAMPLE_URL, status=401, json={"detail": f"synthetic {PLANTED_ACCESS_TOKEN}"})


@TRIGGERS
def test_a_renewal_during_use_leaks_nothing(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    trigger: str,
) -> None:
    need_a_renewal(harness_run, logged_out_client, http, session_dir, trigger)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})

    with leak_check(*PLANTED) as check:
        logged_out_client.fetch_sample()

    assert check.records


@TRIGGERS
@pytest.mark.parametrize(
    ("reply", "raised"),
    [
        (
            {"status": 400, "json": {"error": "invalid_grant", "token": PLANTED_REFRESH_TOKEN}},
            FullLoginRequiredError,
        ),
        (
            {"body": httpx2.ReadTimeout(f"synthetic {PLANTED_REFRESH_TOKEN}")},
            FullLoginRequiredError,
        ),
        ({"status": 429, "json": {"token": PLANTED_REFRESH_TOKEN}}, RetryLaterError),
    ],
    ids=["refused", "timeout", "retry-later"],
)
def test_a_failed_renewal_during_use_leaks_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    trigger: str,
    reply: dict[str, Any],
    raised: type[Exception],
) -> None:
    need_a_renewal(harness_run, logged_out_client, http, session_dir, trigger)
    http.post(TOKEN_URL, **reply)

    with pytest.raises(raised), leak_check(*PLANTED):
        logged_out_client.fetch_sample()


def test_a_session_that_cant_be_refreshed_leaks_nothing(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    logged_out_client.login_with_tokens(refresh_token=PLANTED_REFRESH_TOKEN)

    with pytest.raises(FullLoginRequiredError), leak_check(*PLANTED):
        logged_out_client.fetch_sample()


def test_a_later_call_on_a_dead_pair_leaks_nothing(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_dir: Path
) -> None:
    need_a_renewal(harness_run, logged_out_client, http, session_dir, "before-request")
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    with pytest.raises(FullLoginRequiredError):
        logged_out_client.fetch_sample()

    with pytest.raises(FullLoginRequiredError), leak_check(*PLANTED):
        logged_out_client.fetch_sample()
