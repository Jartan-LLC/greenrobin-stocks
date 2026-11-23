"""The request path's limits, each client's request settings, and the docs written from them.

The limits are constants here, and both docstring fragments are built from them, so the
reference page states the values the code uses.
"""

import math
from dataclasses import dataclass
from typing import Final

import httpx2

from greenrobin_stocks._core import OMITTED, ClientState
from greenrobin_stocks._request.hooks import NO_SESSION_HOOK, SessionHook

# Seconds each wait of one request may take (connect, write, read, pool) by default.
DEFAULT_TIMEOUT: Final = 30.0
# The wait before each retry when the answer gives no readable ``Retry-After``.
BACKOFF: Final = (1.0, 2.0, 4.0)
# A GET answered 429 or 503 is sent again at most this many times, one per backoff step...
MAX_RETRIES: Final = len(BACKOFF)
# ...waiting at most this many seconds in all.
MAX_RETRY_WAIT: Final = 30.0

# The backoff steps as the docs state them, such as "1, 2 and 4".
BACKOFF_TEXT: Final = (
    ", ".join(f"{seconds:g}" for seconds in BACKOFF[:-1]) + f" and {BACKOFF[-1]:g}"
)

# Completes the ``timeout`` entry of both constructors' docstrings, after "in seconds."
TIMEOUT_DOC: Final = (
    f" It bounds each wait of every request (connecting, sending, the answer, a free"
    f" connection), {DEFAULT_TIMEOUT:g} seconds each by default, and must be a positive,"
    f" finite number. Passed with ``http_client``, it replaces that client's bounds; left"
    f" out, each wait keeps the bound ``http_client`` sets, and one it leaves unbounded gets"
    f" the default."
)

# Added to both clients' docstrings: the rules every request follows.
CLIENT_DOC: Final = (
    f"Every request's waits are bounded by ``timeout``, {DEFAULT_TIMEOUT:g} seconds each by\n"
    f"default; a caller-built ``http_client`` keeps its own bounds when ``timeout`` is left\n"
    f"out. A request that runs the session hook and is answered 401 is sent once more.\n"
    f"A POST, PATCH or DELETE is sent once: never again after a timeout, a lost connection\n"
    f"or any other answer but a 307 or 308 redirect, which sends it on with its body to the\n"
    f"URL the redirect names; httpx2 drops ``Authorization`` when that URL is on another\n"
    f"host. A GET answered 429 or 503 waits as its ``Retry-After`` asks and is sent again,\n"
    f"at most {MAX_RETRIES} times and {MAX_RETRY_WAIT:g} seconds of waiting in all; without a\n"
    f"readable ``Retry-After`` it waits {BACKOFF_TEXT} seconds in turn. Any other 429 or 503\n"
    f"raises ``RetryLaterError``. Every request carries the ``User-Agent``\n"
    f"``greenrobin-stocks/<version>``."
)


@dataclass
class RequestSettings:
    """One client's request settings.

    Attributes:
        timeout: The validated ``timeout`` in seconds, or ``OMITTED`` if left out.
        session_hook: The session hook the client's hooked requests call.
    """

    timeout: float
    session_hook: SessionHook = NO_SESSION_HOOK


def _validated(timeout: object) -> float:
    if timeout is OMITTED:
        return OMITTED
    if isinstance(timeout, bool) or not isinstance(timeout, int | float):
        msg = f"timeout must be a positive number of seconds, not {type(timeout).__name__}"
        raise TypeError(msg)
    try:
        seconds = float(timeout)
    except OverflowError:
        msg = "timeout must be a positive number of seconds, not an int too large for a float"
        raise ValueError(msg) from None
    if not 0 < seconds < math.inf:  # NaN fails both comparisons
        msg = f"timeout must be a positive number of seconds, not {timeout!r}"
        raise ValueError(msg)
    return seconds


def construct(state: ClientState, timeout: float) -> None:
    """Check ``timeout`` and register a new client's request settings; called once per client.

    Args:
        state: The new client's state.
        timeout: The constructor's ``timeout``, as given, ``OMITTED`` included.

    Raises:
        TypeError: ``timeout`` is not an ``int`` or ``float`` (a ``bool`` included).
        ValueError: ``timeout`` is zero, negative, NaN, infinite or too large for a float.
    """
    state.register(RequestSettings(_validated(timeout)))


def install_session_hook(state: ClientState, hook: SessionHook) -> None:
    """Set the session hook of one client; ``NO_SESSION_HOOK`` restores the default.

    A request already running keeps the hook it read when it started.

    Args:
        state: The client's state.
        hook: The hook its hooked requests call from now on.
    """
    state.get(RequestSettings).session_hook = hook


def request_timeout(
    settings: RequestSettings, http: httpx2.Client | httpx2.AsyncClient
) -> httpx2.Timeout:
    """Return the bound of one request, read from the settings and the httpx2 client now.

    Args:
        settings: The client's request settings.
        http: The client's httpx2 client, only read.

    Returns:
        The passed ``timeout`` on all four waits; when it was left out, each wait ``http``
        bounds keeps that bound, and each other gets ``DEFAULT_TIMEOUT``.
    """
    if settings.timeout is not OMITTED:
        return httpx2.Timeout(settings.timeout)
    bounds = http.timeout
    return httpx2.Timeout(
        connect=_or_default(bounds.connect),
        read=_or_default(bounds.read),
        write=_or_default(bounds.write),
        pool=_or_default(bounds.pool),
    )


def _or_default(bound: float | None) -> float:
    return DEFAULT_TIMEOUT if bound is None else bound
