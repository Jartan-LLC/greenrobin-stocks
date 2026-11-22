"""One rotation however a session file is shared by ``Client``s on threads.

Every sharer is a ``GuardedClient`` storing its session in one file under ``tmp_path``, on one
``TokenEndpoint`` that rotates the pair and refuses a used refresh token, counting refreshes
across all of them. Two ``Client``s can only race from two threads, so two clients on two
threads stand for "two clients in one process". Each case
holds the first refresh until the other sharers have been answered 401 or entered their
renewal, so the race is shown, not hoped for; joins are bounded, so a deadlock fails the case.
"""

import threading
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import cast

import httpx2
import pytest

from greenrobin_stocks import FullLoginRequiredError, LoginKind, SessionUsernameMismatchError
from greenrobin_stocks._sessions.state import SessionRecord
from tests.harness import FakeClock, build_client
from tests.request.leak_check import leak_check
from tests.sessions import support
from tests.sessions.cross_process import (
    INITIAL_PAIR,
    SAMPLE_ANSWER,
    WAIT_SECONDS,
    TokenEndpoint,
    arrive_on_renew,
    bearer,
    locked_load,
    rotated_pair,
)
from tests.sessions.renewal_support import (
    OTHER_ACCESS_TOKEN,
    OTHER_REFRESH_TOKEN,
    GuardedClient,
    bound_clients,
)
from tests.sessions.support import PLANTED_DEVICE_TOKEN, USERNAME

pytestmark = pytest.mark.unit

START = FakeClock().now()
LIFETIME = 3600
# The threads sharing one Client, and the calls each sharer makes while loads are checked.
THREADS_ON_ONE_CLIENT = 4
CALLS_PER_SHARER = 5

OLD = bearer(INITIAL_PAIR[0])
NEW = bearer(rotated_pair(1)[0])

MakeClient = Callable[[TokenEndpoint], GuardedClient]


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


@pytest.fixture
def make_client(session_dir: Path) -> Iterator[MakeClient]:
    """Build logged-out ``GuardedClient``s on the shared file, each on its own fake clock."""
    built: list[GuardedClient] = []
    client_class = bound_clients(session_path=session_dir)[0]

    def make(endpoint: TokenEndpoint) -> GuardedClient:
        client = build_client(client_class, handler=endpoint.handle, logged_in=False)
        built.append(client)
        return client

    yield make
    for client in built:
        cast("httpx2.Client", client._state.http).close()


def write_session(
    session_file: Path, *, expires_in: int | None = LIFETIME, username: str | None = None
) -> None:
    """The shared file: the initial pair, issued at the clients' start time."""
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=START, expires_in=expires_in, username=username),
    )


def expire_by_clock(*clients: GuardedClient) -> None:
    for client in clients:
        cast("FakeClock", client._state.clock).sleep(LIFETIME + 1)


def run_together(calls: Sequence[Callable[[], object]]) -> list[object]:
    """Run each call on its own thread, released at once; each result, or what it raised."""
    barrier = threading.Barrier(len(calls))
    results: list[object] = [None] * len(calls)

    def run(index: int, call: Callable[[], object]) -> None:
        barrier.wait(WAIT_SECONDS)
        try:
            results[index] = call()
        except Exception as error:  # the case asserts on every result
            results[index] = error

    threads = [
        threading.Thread(target=run, args=(index, call), daemon=True)
        for index, call in enumerate(calls)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT_SECONDS)
    assert not any(thread.is_alive() for thread in threads), "a sharer thread deadlocked"
    return results


# Two Clients on two threads, each expired by its own clock


def test_two_clients_on_two_threads_expired_by_clock_rotate_once(
    make_client: MakeClient, session_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN two clients logged in from one file, both past expiry, the refresh held until
    # both have entered their renewal
    endpoint = TokenEndpoint(hold_arrivals=2)
    arrive_on_renew(monkeypatch, endpoint)
    write_session(session_file)
    first, second = make_client(endpoint), make_client(endpoint)
    first.login()
    second.login()
    expire_by_clock(first, second)

    # WHEN both make a guarded call at once
    results = run_together([first.fetch_sample, second.fetch_sample])

    # THEN one refresh, both calls return, and both requests carry the new token
    counts = endpoint.counts()
    assert results == [SAMPLE_ANSWER, SAMPLE_ANSWER]
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (NEW, NEW)


# The same two clients, not expired, both answered 401


def two_clients_answered_401(make_client: MakeClient, session_file: Path) -> TokenEndpoint:
    """Two clients' calls answered 401, the refresh held until both were."""
    endpoint = TokenEndpoint(hold_for=2)
    write_session(session_file)
    first, second = make_client(endpoint), make_client(endpoint)
    first.login()
    second.login()
    endpoint.expire()

    results = run_together([first.fetch_sample, second.fetch_sample])

    assert results == [SAMPLE_ANSWER, SAMPLE_ANSWER]
    return endpoint


def test_two_clients_on_two_threads_answered_401_rotate_once_and_resend_once(
    make_client: MakeClient, session_file: Path
) -> None:
    # GIVEN / WHEN two clients' calls are both answered 401 for the old token
    endpoint = two_clients_answered_401(make_client, session_file)

    # THEN one refresh, and each request was resent exactly once, with the new token
    counts = endpoint.counts()
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (OLD, OLD, NEW, NEW)


def test_two_threads_sharing_a_file_leak_no_token(
    make_client: MakeClient, session_file: Path
) -> None:
    # GIVEN the planted pair, device token and the pair the refresh rotates to
    planted = (*INITIAL_PAIR, *rotated_pair(1), PLANTED_DEVICE_TOKEN)

    # WHEN the two 401-answered clients' rotation and adoption run inside the leak check
    with leak_check(*planted) as check:
        two_clients_answered_401(make_client, session_file)

    # THEN no record holds a planted value, and the renewal's records were captured
    assert any(record.name.endswith("renewal") for record in check.records)


# Several threads on one Client


def test_several_threads_on_one_expired_client_rotate_once(
    make_client: MakeClient, session_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN one client past expiry, the refresh held until every thread entered its renewal
    endpoint = TokenEndpoint(hold_arrivals=THREADS_ON_ONE_CLIENT)
    arrive_on_renew(monkeypatch, endpoint)
    write_session(session_file)
    client = make_client(endpoint)
    client.login()
    expire_by_clock(client)

    # WHEN several threads make a guarded call on it at once
    results = run_together([client.fetch_sample] * THREADS_ON_ONE_CLIENT)

    # THEN one refresh, and every call returns with the new token
    counts = endpoint.counts()
    assert results == [SAMPLE_ANSWER] * THREADS_ON_ONE_CLIENT
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (NEW,) * THREADS_ON_ONE_CLIENT


# A stale sharer uses the pair another sharer saved


@pytest.mark.parametrize("stale_by", ["clock", "401"])
def test_a_stale_sharer_adopts_the_pair_in_the_file_without_a_refresh(
    make_client: MakeClient, session_file: Path, stale_by: str
) -> None:
    # GIVEN A and B logged in from one file, and A has renewed
    endpoint = TokenEndpoint()
    write_session(session_file)
    first, second = make_client(endpoint), make_client(endpoint)
    first.login()
    second.login()
    if stale_by == "clock":
        expire_by_clock(first, second)
    else:
        endpoint.expire()
    assert first.fetch_sample() == SAMPLE_ANSWER
    assert endpoint.counts().refreshes == 1

    # WHEN B next finds its own token stale
    result = second.fetch_sample()

    # THEN B read the file's pair: no refresh of its own, and its request carries A's token
    counts = endpoint.counts()
    assert result == SAMPLE_ANSWER
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations[-1] == NEW
    assert second._state.headers()["Authorization"] == NEW


# A client that raised the full-login exception, revived by another's pair


def test_a_client_with_a_dead_pair_uses_the_pair_another_sharer_saved(
    make_client: MakeClient, session_file: Path
) -> None:
    # GIVEN B raised FullLoginRequiredError because its refresh was refused
    endpoint = TokenEndpoint(refusing=True)
    write_session(session_file, expires_in=None)
    first, second = make_client(endpoint), make_client(endpoint)
    first.login()
    second.login()
    endpoint.expire()
    with pytest.raises(FullLoginRequiredError):
        second.fetch_sample()
    # ... and then A renewed and saved a different pair
    endpoint.set_refusing(False)
    assert first.fetch_sample() == SAMPLE_ANSWER
    before = endpoint.counts()
    assert (before.refreshes, before.refused) == (1, 1)

    # WHEN B makes its next guarded call
    result = second.fetch_sample()

    # THEN it uses A's pair with no refresh, and returns its result
    after = endpoint.counts()
    assert result == SAMPLE_ANSWER
    assert (after.refreshes, after.refused) == (1, 1)
    assert after.sample_authorizations[-1] == NEW


# Threads: a username's clients adopt only a pair recorded for that username


def test_two_clients_of_one_username_on_two_threads_rotate_once_and_adopt(
    make_client: MakeClient, session_file: Path
) -> None:
    # GIVEN two clients logged in as USERNAME from one file, both answered 401, the refresh
    # held until both were
    endpoint = TokenEndpoint(hold_for=2)
    write_session(session_file, username=USERNAME)
    first, second = make_client(endpoint), make_client(endpoint)
    first.login(USERNAME)
    second.login(USERNAME)
    endpoint.expire()

    # WHEN both make a guarded call at once
    results = run_together([first.fetch_sample, second.fetch_sample])

    # THEN one refresh: the other client adopted the pair saved for its username
    counts = endpoint.counts()
    assert results == [SAMPLE_ANSWER, SAMPLE_ANSWER]
    assert not counts.hold_timed_out
    assert (counts.refreshes, counts.refused) == (1, 0)
    assert counts.sample_authorizations == (OLD, OLD, NEW, NEW)


def test_a_token_login_on_another_thread_makes_a_username_client_raise_at_renewal(
    make_client: MakeClient, session_file: Path
) -> None:
    # GIVEN a client logged in as USERNAME, then a token login of other tokens on the same
    # file, from another client on another thread
    endpoint = TokenEndpoint()
    write_session(session_file, username=USERNAME)
    client, other = make_client(endpoint), make_client(endpoint)
    client.login(USERNAME)
    results = run_together(
        [
            lambda: other.login_with_tokens(
                access_token=OTHER_ACCESS_TOKEN,
                refresh_token=OTHER_REFRESH_TOKEN,
                device_token=PLANTED_DEVICE_TOKEN,
            )
        ]
    )
    assert results == [None]
    data = session_file.read_bytes()
    endpoint.expire()

    # WHEN the first client's call is answered 401
    with pytest.raises(SessionUsernameMismatchError):
        client.fetch_sample()

    # THEN no refresh was sent, and the file and the client's pair are as they were
    counts = endpoint.counts()
    assert (counts.refreshes, counts.refused) == (0, 0)
    assert session_file.read_bytes() == data
    assert client._state.headers()["Authorization"] == OLD


# Threads: concurrent login() on one refused stored session


def test_concurrent_logins_on_a_refused_stored_session_rotate_once(
    make_client: MakeClient, session_file: Path
) -> None:
    # GIVEN a stored session whose check is refused 401, each check answered only once
    # both clients' checks have arrived, so both loaded the old pair before either 401
    endpoint = TokenEndpoint(expired=True)
    endpoint.hold_checks(2)
    write_session(session_file)
    first, second = make_client(endpoint), make_client(endpoint)

    # WHEN both call login() at once
    results = run_together([first.login, second.login])

    # THEN both checks were refused, yet one refresh, no login, verification or approval
    # request (the prompts would fail the case), and both are logged in from the stored
    # session with the new pair: each went from its refused check to the renewal
    counts = endpoint.counts()
    assert results == [None, None]
    assert not counts.hold_timed_out
    assert counts.checks_refused == 2
    assert (counts.refreshes, counts.refused, counts.logins) == (1, 0, 0)
    assert counts.unexpected == ()
    for client in (first, second):
        assert client.get_login_state().kind is LoginKind.STORED_SESSION
        assert client.fetch_sample() == SAMPLE_ANSWER
    assert endpoint.counts().sample_authorizations == (NEW, NEW)


# Threads: every load sees a whole session while sharers rotate


def test_readers_only_ever_load_a_whole_session_while_threads_rotate(
    make_client: MakeClient, session_file: Path
) -> None:
    # GIVEN two sharers whose every call renews (each answer's lifetime is within the
    # margin), and a reader loading the file in a loop
    endpoint = TokenEndpoint(answer_expires_in=1)
    write_session(session_file, expires_in=1)
    sharers = [make_client(endpoint), make_client(endpoint)]
    for sharer in sharers:
        sharer.login()
    reader = make_client(endpoint)
    loads: list[SessionRecord | None] = []
    done = threading.Event()

    def read_until_done() -> None:
        while not done.is_set():
            loads.append(support.run_on(reader, lambda _: locked_load(session_file)))

    reading = threading.Thread(target=read_until_done, daemon=True)
    reading.start()

    # WHEN the sharers renew and save on their threads
    try:
        results = run_together(
            [
                lambda s=sharer: [s.fetch_sample() for _ in range(CALLS_PER_SHARER)]
                for sharer in sharers
            ]
        )
    finally:
        done.set()
        reading.join(WAIT_SECONDS)
    assert not reading.is_alive()

    # THEN every call returned, and each load held one whole pair the endpoint issued
    counts = endpoint.counts()
    assert results == [[SAMPLE_ANSWER] * CALLS_PER_SHARER] * len(sharers)
    assert counts.refreshes >= 2
    assert counts.refused == 0
    assert loads
    issued = set(counts.issued)
    for loaded in loads:
        assert loaded is not None
        assert (loaded.access_token, loaded.refresh_token) in issued
        assert loaded.device_token == PLANTED_DEVICE_TOKEN
