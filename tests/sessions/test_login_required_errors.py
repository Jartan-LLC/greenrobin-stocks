"""Every "log in again" failure of a session call is a ``LoginRequiredError``.

A dead session's ``FullLoginRequiredError`` derives from ``LoginRequiredError``, so one
``except LoginRequiredError`` catches it, on both clients. A logout during ``refresh_token()``
ends the call with a plain ``LoginRequiredError`` whose text is fixed: the client holds no
session, not a dead one. The logout runs while the refresh is held at the token endpoint, on
another thread for a ``Client`` and another task for an ``AsyncClient``; every wait is bounded.
"""

import asyncio
import copy
import pickle
from collections.abc import Callable
from pathlib import Path

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    FullLoginRequiredError,
    GreenrobinStocksError,
    LoginRequiredError,
)
from greenrobin_stocks._sessions.errors import _FULL_LOGIN_MESSAGE
from greenrobin_stocks._sessions.refresh import _LOGGED_OUT_MESSAGE
from tests.harness import FakeClock, build_client
from tests.sessions import renewal_support, support
from tests.sessions.cross_process import WAIT_SECONDS, TokenEndpoint, rotated_pair
from tests.sessions.refresh_support import RefreshGate
from tests.sessions.renewal_support import GuardedClient, async_guarded_client
from tests.sessions.sharing_support import Running, close_sync
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    USERNAME,
)

pytestmark = pytest.mark.unit

LIFETIME = 3600


@pytest.fixture
def harness_clients() -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(store_session=False)


# The hierarchy


def test_full_login_required_is_a_login_required_error_and_takes_no_argument() -> None:
    assert FullLoginRequiredError.__bases__ == (LoginRequiredError,)
    assert issubclass(FullLoginRequiredError, GreenrobinStocksError)
    assert str(FullLoginRequiredError()) == _FULL_LOGIN_MESSAGE
    with pytest.raises(TypeError):
        FullLoginRequiredError("another message")  # pyright: ignore[reportCallIssue] -- the refused argument is the test


def test_a_renewal_s_full_login_required_is_caught_as_login_required(
    logged_out_client: GuardedClient,
) -> None:
    # GIVEN a session with no device token, which can't be refreshed
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN, refresh_token=PLANTED_REFRESH_TOKEN
    )

    # WHEN its renewal fails, under a handler for LoginRequiredError
    caught: LoginRequiredError | None = None
    try:
        logged_out_client.refresh_token()
    except LoginRequiredError as error:
        caught = error

    # THEN the handler caught the renewal's FullLoginRequiredError
    assert type(caught) is FullLoginRequiredError
    assert str(caught) == _FULL_LOGIN_MESSAGE


def pickled(error: FullLoginRequiredError) -> object:
    return pickle.loads(pickle.dumps(error))  # noqa: S301 -- loads only what it dumped


REBUILDS: list[Callable[[FullLoginRequiredError], object]] = [pickled, copy.copy, copy.deepcopy]


@pytest.mark.parametrize("rebuild", REBUILDS, ids=["pickle", "copy", "deepcopy"])
def test_full_login_required_rebuilds_as_its_own_type_with_its_fixed_message(
    rebuild: Callable[[FullLoginRequiredError], object],
) -> None:
    rebuilt = rebuild(greenrobin_stocks.FullLoginRequiredError())

    assert type(rebuilt) is FullLoginRequiredError
    assert isinstance(rebuilt, LoginRequiredError)
    assert str(rebuilt) == _FULL_LOGIN_MESSAGE


# A logout during refresh_token()


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture(autouse=True)
def _session(session_dir: Path) -> None:
    """A stored session of ``USERNAME``'s, issued now: the endpoint's initial pair."""
    support.write_session_file(
        session_dir / "robinhood.session.json",
        support.saved_record(issued_at=FakeClock().now(), expires_in=LIFETIME, username=USERNAME),
    )


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def planted_values(session_dir: Path) -> list[str]:
    """Every value a logged-out message must not hold: tokens, username and paths."""
    return [
        PLANTED_ACCESS_TOKEN,
        PLANTED_REFRESH_TOKEN,
        PLANTED_DEVICE_TOKEN,
        *rotated_pair(1),
        USERNAME,
        str(session_dir),
        session_dir.name,
    ]


def assert_logged_out_error(outcome: object, session_dir: Path) -> None:
    assert type(outcome) is LoginRequiredError
    text = str(outcome)
    assert text == _LOGGED_OUT_MESSAGE
    assert [value for value in planted_values(session_dir) if value in text] == []


def test_a_logout_during_refresh_token_on_another_thread_raises_login_required(
    session_dir: Path,
) -> None:
    # GIVEN a client logged in from its stored session, its refresh held at the endpoint
    gate = RefreshGate(TokenEndpoint())
    cls = renewal_support.bound_clients(session_path=session_dir)[0]
    client = build_client(cls, handler=gate.handle, logged_in=False, clock=FakeClock())
    try:
        client.login(USERNAME)
        renewing = Running(client.refresh_token)
        assert gate.entered.wait(WAIT_SECONDS)

        # WHEN another thread logs the client out, then the refresh is answered
        client.logout()
        gate.release.set()
        outcome = renewing.join()

        # THEN the call raised the plain exception with its fixed text
        assert not gate.timed_out
        assert_logged_out_error(outcome, session_dir)
        assert not client.get_login_state().logged_in
    finally:
        close_sync(client)


def test_a_logout_during_refresh_token_on_another_task_raises_login_required(
    session_dir: Path,
) -> None:
    gate = RefreshGate(TokenEndpoint())

    async def main() -> tuple[object, bool]:
        client = async_guarded_client(gate.handle_async, session_path=session_dir)
        try:
            await client.login(USERNAME)
            renewing = asyncio.ensure_future(client.refresh_token())
            assert await asyncio.to_thread(gate.entered.wait, WAIT_SECONDS)
            await client.logout()
            gate.release.set()
            (outcome,) = await asyncio.wait_for(
                asyncio.gather(renewing, return_exceptions=True), WAIT_SECONDS
            )
            return outcome, (await client.get_login_state()).logged_in
        finally:
            http = client._state.http
            assert isinstance(http, httpx2.AsyncClient)
            await http.aclose()

    outcome, logged_in = asyncio.run(main())

    assert not gate.timed_out
    assert_logged_out_error(outcome, session_dir)
    assert not logged_in
