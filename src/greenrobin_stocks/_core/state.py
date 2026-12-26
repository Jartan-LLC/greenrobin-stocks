"""Per-client state: the httpx2 client, package headers, login flag, clock, slot states and streams."""

import asyncio
import threading
from typing import Generic, TypeAlias, TypeVar, cast

import httpx2

from greenrobin_stocks._core.clock import Clock, SystemClock
from greenrobin_stocks._core.connection import Connection
from greenrobin_stocks._core.errors import REPORT_BUG
from greenrobin_stocks._core.headers import DEFAULT_HEADERS

_T = TypeVar("_T")
_Http_co = TypeVar("_Http_co", bound=httpx2.Client | httpx2.AsyncClient, covariant=True)


class ClientStateOn(Generic[_Http_co]):
    """One client's state, generic over the httpx2 client it holds.

    Routines read it; only the client and its slots change it, through its methods.
    ``ClientState`` names it on either kind of httpx2 client.

    The package headers live here, never on the httpx2 client: whoever builds a request
    passes ``headers()``, so a caller-built httpx2 client's own settings are never changed
    and two clients on one httpx2 client keep separate headers. Each header change is one
    step under the state's lock, and ``headers()`` is one snapshot, so threads may share a
    state.

    It also records the stream connections the client opened and hasn't closed, in the
    order they opened: ``add_stream`` (or ``keep_stream``), ``remove_stream`` and
    ``open_streams``, each one step under the lock. For the client's close it records the
    upgrade attempts in flight, from just before one is sent until its connection is added
    or the attempt ends without one (``begin_upgrade``, ``end_upgrade``), and holds the
    closed mark (``mark_closed``, read as ``closed``), set once and never cleared, under
    which no upgrade begins, so ``wait_no_upgrades`` and ``await_no_upgrades`` end once
    every upgrade begun before the mark has. Each attempt is an object its opening makes,
    and ending one already ended changes nothing, so the opening can end its attempt in a
    ``finally`` whatever an interrupt cut short.
    """

    def __init__(self, http: _Http_co, *, owns_http: bool) -> None:
        """Hold ``http``; ``owns_http`` says the client built it, so closing it is the client's."""
        self._http = http
        self._owns_http = owns_http
        self._lock = threading.Lock()
        self._headers = httpx2.Headers(DEFAULT_HEADERS)
        self._logged_in = False
        self._clock: Clock = SystemClock()
        self._slots: dict[type, object] = {}
        # A dict keeps insertion order, as a set doesn't.
        self._streams: dict[Connection, None] = {}
        self._upgrades: set[object] = set()
        self._closed = False
        self._no_upgrades = threading.Condition(self._lock)
        # Made by an awaited wait and dropped once set, so no event outlives its loop.
        self._idle: asyncio.Event | None = None

    @property
    def http(self) -> _Http_co:
        """The httpx2 client requests are built with and sent on."""
        return self._http

    @property
    def owns_http(self) -> bool:
        """Whether the client built its httpx2 client, rather than its caller."""
        return self._owns_http

    @property
    def logged_in(self) -> bool:
        """Whether the client is logged in; ``set_logged_in`` changes it."""
        return self._logged_in

    def set_logged_in(self, logged_in: bool) -> None:
        """Mark the client logged in or out; for the login flow and the test harness only."""
        self._logged_in = logged_in

    @property
    def clock(self) -> Clock:
        """The clock the client reads "now" from and waits on; ``set_clock`` replaces it."""
        return self._clock

    def set_clock(self, clock: Clock) -> None:
        """Replace the clock the client reads "now" from and waits on; for the test harness only."""
        self._clock = clock

    def headers(self) -> httpx2.Headers:
        """Return a copy of the package headers, to pass to ``build_request``."""
        with self._lock:
            return self._headers.copy()

    def set_header(self, name: str, value: str) -> None:
        """Set the package header ``name``, replacing one of the same name in any case."""
        with self._lock:
            self._headers[name] = value

    def remove_header(self, name: str) -> None:
        """Remove the package header ``name``; an absent one is no change."""
        with self._lock:
            self._headers.pop(name, None)

    def add_stream(self, connection: Connection, attempt: object) -> None:
        """Record ``connection`` as an open stream connection and end ``attempt``, which opened it."""
        with self._lock:
            self._streams[connection] = None
            self._end_upgrade(attempt)

    def keep_stream(self, connection: Connection) -> None:
        """Record ``connection`` as an open stream connection, ending no attempt.

        A driver records this way each connection an open effect returns, before the routine
        resumes with it, so the client's close ends it whatever ends the run; the holder's
        ``add_stream`` records it again.
        """
        with self._lock:
            self._streams[connection] = None

    def remove_stream(self, connection: Connection) -> None:
        """Forget ``connection`` once it is closed; one not recorded is no change."""
        with self._lock:
            self._streams.pop(connection, None)

    def open_streams(self) -> tuple[Connection, ...]:
        """Return the open stream connections, in the order they were added, as one snapshot."""
        with self._lock:
            return tuple(self._streams)

    def begin_upgrade(self, attempt: object) -> bool:
        """Record ``attempt``, an upgrade about to be sent; ``False``, recording nothing, once closed."""
        with self._lock:
            if self._closed:
                return False
            self._upgrades.add(attempt)
            return True

    def end_upgrade(self, attempt: object) -> None:
        """End ``attempt``; one already ended, or never begun, changes nothing."""
        with self._lock:
            self._end_upgrade(attempt)

    def _end_upgrade(self, attempt: object) -> None:
        # Called under the lock. The waiters are woken on every end that leaves none in
        # flight, not only the first: an interrupt may have cut the first end's wake short.
        self._upgrades.discard(attempt)
        if self._upgrades:
            return
        self._no_upgrades.notify_all()
        if self._idle is not None:
            # Every awaited wait runs on the loop that ends the upgrade, so setting is safe.
            self._idle.set()
            self._idle = None

    @property
    def closed(self) -> bool:
        """Whether the client's close has begun; once set, no request or upgrade is sent."""
        return self._closed

    def mark_closed(self) -> None:
        """Mark the client closed, for good: marking it again changes nothing."""
        with self._lock:
            self._closed = True

    def wait_no_upgrades(self) -> None:
        """Block until no upgrade is in flight; for ``Client``, under the closed mark."""
        with self._no_upgrades:
            self._no_upgrades.wait_for(lambda: not self._upgrades)

    async def await_no_upgrades(self) -> None:
        """Await, without blocking the loop, until no upgrade is in flight; for ``AsyncClient``."""
        with self._lock:
            if not self._upgrades:
                return
            if self._idle is None:
                self._idle = asyncio.Event()
            idle = self._idle
        await idle.wait()

    def register(self, slot_state: object) -> None:
        """Register a slot's state object, once per class, from the slot's construction hook.

        Args:
            slot_state: The slot's state object, read back by its class with ``get``.

        Raises:
            ValueError: An object of the same class is already registered.
        """
        cls = type(slot_state)
        with self._lock:
            if cls in self._slots:
                msg = f"{cls.__qualname__} is already registered on this client; {REPORT_BUG}"
                raise ValueError(msg)
            self._slots[cls] = slot_state

    def get(self, cls: type[_T]) -> _T:
        """Return the registered slot state of class ``cls``.

        Args:
            cls: The slot state's class.

        Returns:
            The object registered for ``cls``.

        Raises:
            LookupError: No object of that class is registered.
        """
        try:
            return cast("_T", self._slots[cls])
        except KeyError:
            msg = f"{cls.__qualname__} is not registered on this client; {REPORT_BUG}"
            raise LookupError(msg) from None


ClientState: TypeAlias = ClientStateOn[httpx2.Client] | ClientStateOn[httpx2.AsyncClient]
"""The state of either client, which routines and slots take."""


def sync_http(state: ClientState) -> httpx2.Client:
    """Return the state's httpx2 client, which a sync driver needs to be an ``httpx2.Client``.

    Raises:
        TypeError: The state holds an ``httpx2.AsyncClient``.
    """
    http = state.http
    if not isinstance(http, httpx2.Client):
        msg = f"the sync driver needs a state on an httpx2.Client; {REPORT_BUG}"
        raise TypeError(msg)
    return http


def async_http(state: ClientState) -> httpx2.AsyncClient:
    """Return the state's httpx2 client, which the async driver needs to be async.

    Raises:
        TypeError: The state holds an ``httpx2.Client``.
    """
    http = state.http
    if not isinstance(http, httpx2.AsyncClient):
        msg = f"the async driver needs a state on an httpx2.AsyncClient; {REPORT_BUG}"
        raise TypeError(msg)
    return http


def new_sync_state(http_client: httpx2.Client | None) -> ClientState:
    """Return the state of a ``Client`` on ``http_client``, or on an httpx2 client of its own.

    Args:
        http_client: A caller-built httpx2 client, used as given; or None to build one that
            follows redirects and sets no timeout of its own.

    Returns:
        A new state.

    Raises:
        TypeError: ``http_client`` is not an ``httpx2.Client``.
    """
    if http_client is not None:
        if not isinstance(http_client, httpx2.Client):  # pyright: ignore[reportUnnecessaryIsInstance] -- an untyped caller can pass any object
            msg = f"http_client must be an httpx2.Client, not {type(http_client).__name__}"
            raise TypeError(msg)
        return ClientStateOn(http_client, owns_http=False)
    return ClientStateOn(httpx2.Client(follow_redirects=True, timeout=None), owns_http=True)


def new_async_state(http_client: httpx2.AsyncClient | None) -> ClientState:
    """Return the state of an ``AsyncClient``, as ``new_sync_state`` does for a ``Client``.

    Args:
        http_client: A caller-built httpx2 async client, used as given; or None to build one
            that follows redirects and sets no timeout of its own.

    Returns:
        A new state.

    Raises:
        TypeError: ``http_client`` is not an ``httpx2.AsyncClient``.
    """
    if http_client is not None:
        if not isinstance(http_client, httpx2.AsyncClient):  # pyright: ignore[reportUnnecessaryIsInstance] -- an untyped caller can pass any object
            msg = f"http_client must be an httpx2.AsyncClient, not {type(http_client).__name__}"
            raise TypeError(msg)
        return ClientStateOn(http_client, owns_http=False)
    return ClientStateOn(httpx2.AsyncClient(follow_redirects=True, timeout=None), owns_http=True)
