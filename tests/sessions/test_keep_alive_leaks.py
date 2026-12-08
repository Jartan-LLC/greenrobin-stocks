"""No keep-alive path puts a token or the device token in a record or message.

Each path runs inside the leak check, planted with the stored, renewed and adopted tokens and
the device token, on both clients: a keep-alive renewal, a sharer adopting the file's pair, the
second renewal from an adopted old pair, a refused, timed-out or pairless refresh, a 429 or a
refused connection the call goes ahead after, a 429 near expiry, a session with no device
token, and the constructor refusing an age. A raising path pairs ``pytest.raises`` outside the
check, so the check reads the exception and its cause chain as it leaves the block.
"""

import asyncio
import logging
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, FullLoginRequiredError, RetryLaterError
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun, build_client
from tests.request.leak_check import leak_check
from tests.sessions import renewal_support, support
from tests.sessions.cross_process import INITIAL_PAIR, TokenEndpoint, rotated_pair
from tests.sessions.renewal_support import (
    PLANTED,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
)
from tests.sessions.support import PLANTED_DEVICE_TOKEN, TOKEN_URL

pytestmark = pytest.mark.unit

AGE = 3600
EXPIRES_IN = 86400
# A refused age that looks like a token: the constructor's message must not quote it.
PLANTED_AGE = "age-Kp4Zr7"
SHARED_PLANTED = (*INITIAL_PAIR, *rotated_pair(1), *rotated_pair(2), PLANTED_DEVICE_TOKEN)


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=session_dir, keep_alive_age=AGE)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def log_in_old(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    **fields: Any,
) -> None:
    """A stored-session login of a pair older than the age, not expired; the mock is cleared."""
    record = support.saved_record(
        issued_at=harness_run.clock.now() - (AGE + 1), expires_in=EXPIRES_IN
    )
    support.write_session_file(session_file, replace(record, **fields))
    support.accept_check(http)
    client.login()
    http.reset()


def test_a_keep_alive_renewal_leaks_nothing(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_old(harness_run, logged_out_client, http, session_file)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})

    with leak_check(*PLANTED) as check:
        logged_out_client.fetch_sample()

    assert any("keep_alive" in record.getMessage() for record in check.records)


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 400, "json": {"error": "invalid_grant", "refresh_token": PLANTED[1]}},
        {"body": httpx2.ReadTimeout(f"synthetic {PLANTED[1]}")},
        {"json": {"refresh_token": PLANTED[1], "token_type": "Bearer"}},
    ],
    ids=["refused", "timeout", "pairless"],
)
def test_a_failed_keep_alive_renewal_leaks_nothing(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    reply: dict[str, Any],
) -> None:
    log_in_old(harness_run, logged_out_client, http, session_file)
    http.post(TOKEN_URL, **reply)

    with pytest.raises(FullLoginRequiredError), leak_check(*PLANTED):
        logged_out_client.fetch_sample()


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 429, "json": {"refresh_token": PLANTED[1]}},
        {"body": httpx2.ConnectError(f"synthetic {PLANTED[1]}")},
    ],
    ids=["429", "refused"],
)
def test_a_keep_alive_renewal_that_left_the_pair_leaks_nothing(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    reply: dict[str, Any],
) -> None:
    log_in_old(harness_run, logged_out_client, http, session_file)
    http.post(TOKEN_URL, **reply)
    http.get(SAMPLE_URL, json={"ok": True})

    with leak_check(*PLANTED) as check:
        logged_out_client.fetch_sample()

    assert any(record.levelno == logging.WARNING for record in check.records)


def test_a_renewal_near_expiry_answered_429_leaks_nothing(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_old(harness_run, logged_out_client, http, session_file, expires_in=AGE + 30)
    http.post(TOKEN_URL, status=429, json={"refresh_token": PLANTED[1]})

    with pytest.raises(RetryLaterError), leak_check(*PLANTED):
        logged_out_client.fetch_sample()


def test_an_old_session_without_a_device_token_leaks_nothing(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_old(harness_run, logged_out_client, http, session_file, device_token=None)
    http.get(SAMPLE_URL, json={"ok": True})

    with leak_check(*PLANTED) as check:
        logged_out_client.fetch_sample()

    assert check.records


@pytest.mark.parametrize("cls", [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient])
@pytest.mark.parametrize(
    ("value", "error"), [(-5, ValueError), (PLANTED_AGE, TypeError)], ids=["negative", "str"]
)
def test_a_refused_age_leaks_nothing(
    cls: type[Client] | type[AsyncClient], value: object, error: type[Exception]
) -> None:
    with pytest.raises(error), leak_check(*PLANTED, PLANTED_AGE):
        cls(keep_alive_age=value)  # pyright: ignore[reportArgumentType] -- the refused value is the test


# Sharers: the adoption and the second renewal from an adopted old pair


@pytest.fixture(params=["Client", "AsyncClient"])
def sharers(
    request: pytest.FixtureRequest, session_dir: Path, session_file: Path
) -> Iterator[tuple[FakeClock, TokenEndpoint, Client | AsyncClient, Client | AsyncClient]]:
    """Two guarded clients of the run's kind on one old file, one clock and one endpoint."""
    clock, endpoint = FakeClock(), TokenEndpoint()
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=clock.now() - (AGE + 1), expires_in=EXPIRES_IN),
    )
    pair = renewal_support.bound_clients(session_path=session_dir, keep_alive_age=AGE)
    cls = pair[0] if request.param == "Client" else pair[1]
    built = [
        build_client(cls, handler=endpoint.handle, logged_in=False, clock=clock) for _ in range(2)
    ]
    for client in built:
        support.call(client, "login")
    yield clock, endpoint, built[0], built[1]
    for client in built:
        http = client._state.http
        if isinstance(http, httpx2.Client):
            http.close()
        else:
            asyncio.run(http.aclose())


@pytest.mark.parametrize("later", [0, AGE + 1], ids=["adoption", "second-renewal"])
def test_a_sharer_adopting_or_renewing_from_the_file_s_pair_leaks_nothing(
    sharers: tuple[FakeClock, TokenEndpoint, Client | AsyncClient, Client | AsyncClient],
    later: int,
) -> None:
    clock, endpoint, first, second = sharers

    # WHEN A renews by the keep-alive, then B takes the file's pair (and, once that pair is
    # older than the age, renews from it), inside the leak check
    with leak_check(*SHARED_PLANTED) as check:
        support.call(first, "fetch_sample")
        clock.sleep(later)
        support.call(second, "fetch_sample")

    # THEN no record holds a planted value, and the adoption was captured
    messages = [record.getMessage() for record in check.records]
    assert any("another sharer saved" in message for message in messages)
    assert endpoint.counts().refreshes == (1 if later == 0 else 2)
