"""A renewal whose save fails: the renewing client goes on, the other sharers need a full login.

The store's private write is patched to raise ``OSError`` (portable, unlike a read-only
directory), after Robinhood has rotated the pair. Each case runs on a ``Client`` and on an
``AsyncClient``: two sharers of one file under ``tmp_path``, one ``TokenEndpoint`` that refuses
a used refresh token, inside the leak check with every planted and rotated token.
"""

import asyncio
import logging
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, FullLoginRequiredError
from greenrobin_stocks._sessions import store
from tests.harness import build_client
from tests.request.leak_check import leak_check
from tests.sessions import support
from tests.sessions.cross_process import (
    INITIAL_PAIR,
    SAMPLE_ANSWER,
    TokenEndpoint,
    bearer,
    rotated_pair,
)
from tests.sessions.renewal_support import bound_clients
from tests.sessions.support import PLANTED_DEVICE_TOKEN

pytestmark = pytest.mark.unit

PLANTED = (*INITIAL_PAIR, *rotated_pair(1), PLANTED_DEVICE_TOKEN)
OLD = bearer(INITIAL_PAIR[0])
NEW = bearer(rotated_pair(1)[0])
RENEWAL_LOGGER = "greenrobin_stocks._sessions.renewal"


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


@pytest.fixture(params=["Client", "AsyncClient"])
def sharers(
    request: pytest.FixtureRequest, session_dir: Path, session_file: Path
) -> Iterator[tuple[TokenEndpoint, Client | AsyncClient, Client | AsyncClient]]:
    """The endpoint and two clients of one kind, logged in from the shared file."""
    endpoint = TokenEndpoint()
    support.write_session_file(session_file, support.saved_record(issued_at=None, expires_in=None))
    sync_class, async_class = bound_clients(session_path=session_dir)
    client_class = sync_class if request.param == "Client" else async_class
    clients = [
        build_client(client_class, handler=endpoint.handle, logged_in=False) for _ in range(2)
    ]
    for client in clients:
        support.call(client, "login")
    try:
        yield endpoint, clients[0], clients[1]
    finally:
        for client in clients:
            http = client._state.http
            if isinstance(http, httpx2.AsyncClient):
                asyncio.run(http.aclose())
            else:
                http.close()


def fail_private_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(path: Path, data: bytes) -> None:
        raise OSError(28, "synthetic: no space left on device")

    monkeypatch.setattr(store, "write_private", refuse)


# AC-003-6b: the renewing call carries on with the new pair, the file keeps the old one


def test_a_failed_save_keeps_the_renewing_call_going_and_the_file_whole(
    sharers: tuple[TokenEndpoint, Client | AsyncClient, Client | AsyncClient],
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN A's call answered 401, its refresh rotating the pair, and the file unwritable
    endpoint, renewing, _ = sharers
    before = session_file.read_bytes()
    endpoint.expire()
    fail_private_writes(monkeypatch)

    # WHEN A's guarded call renews
    with leak_check(*PLANTED) as check:
        result = support.call(renewing, "fetch_sample")

    # THEN it returns using the new pair, the file still holds the previous whole session,
    # and one WARNING names the file and says other sharers will need a full login
    assert result == SAMPLE_ANSWER
    assert endpoint.counts().refreshes == 1
    assert endpoint.counts().sample_authorizations == (OLD, NEW)
    assert session_file.read_bytes() == before
    warnings = [record for record in check.records if record.levelno >= logging.WARNING]
    assert [record.name for record in warnings] == [RENEWAL_LOGGER]
    message = warnings[0].getMessage()
    assert str(session_file) in message
    assert "full login" in message


# AC-003-6c: the next sharer to find its token stale raises the full-login exception


def test_after_a_failed_save_the_next_sharer_raises_full_login_required(
    sharers: tuple[TokenEndpoint, Client | AsyncClient, Client | AsyncClient],
    session_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN AC-003-6b's file: A rotated the pair and couldn't save it
    endpoint, renewing, other = sharers
    endpoint.expire()
    fail_private_writes(monkeypatch)
    assert support.call(renewing, "fetch_sample") == SAMPLE_ANSWER

    # WHEN B next finds its token stale (answered 401)
    with pytest.raises(FullLoginRequiredError), leak_check(*PLANTED):
        support.call(other, "fetch_sample")

    # THEN it read the file's dead pair, its one refresh was refused, its call wasn't
    # resent, and it sent no login, verification or approval request
    counts = endpoint.counts()
    assert (counts.refreshes, counts.refused, counts.logins) == (1, 1, 0)
    assert counts.unexpected == ()
    assert counts.sample_authorizations == (OLD, NEW, OLD)
