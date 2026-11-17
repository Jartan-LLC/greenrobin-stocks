"""Synthetic values for the request path's tests, and clients built outside the harness.

Every URL, account number, token and body here is made up. The redirect cases run each
case on the harness's client and on two clients the case builds itself: one with its own
httpx2 client (``Client()``, which follows redirects) and one on a caller-built
``httpx2.Client()`` with httpx2's defaults (which doesn't). Both reach the suite mock
through httpx2's patched default transports.
"""

import asyncio
from collections.abc import Callable, Mapping
from typing import TypeVar

import httpx2

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import ClientState, Routine
from tests.harness import SYNTHETIC_AUTHORIZATION

_T = TypeVar("_T")

API = "https://api.robinhood.com"
NUMMUS = "https://nummus.robinhood.com"
OTHER_HOST = "https://other.example.com"
URL = f"{API}/synthetic/"
ACCOUNT_NUMBER = "5QR00000"
QUERY_VALUE = "synthetic-query-value"
# A URL holding an account number in its path and a query value, and its redacted form.
ACCOUNT_URL = f"{API}/accounts/{ACCOUNT_NUMBER}/positions/?cursor={QUERY_VALUE}"
REDACTED_ACCOUNT_URL = f"{API}/accounts/{{id}}/positions/"
REFUSAL = {"detail": "Not enough buying power."}
HTML = "<html><body>synthetic error page</body></html>"
PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\nsynthetic statement\n%%EOF\n"
# Every value a message must never hold, beside the body it was answered with.
SECRETS = (ACCOUNT_NUMBER, QUERY_VALUE, SYNTHETIC_AUTHORIZATION, "synthetic-harness-token")

HARNESS = "harness"
OWN = "own"
CALLER_BUILT = "caller-built"

Make = Callable[[ClientState], Routine[_T]]


def run(build: str, client: Client, kind: str, make: Make[_T]) -> _T:
    """Run the routine ``make`` gives for a client's state, on the client ``build`` names.

    Args:
        build: ``HARNESS`` (the harness's ``client``), ``OWN`` or ``CALLER_BUILT``.
        client: The harness's client for the case.
        kind: The run's kind, ``"Client"`` or ``"AsyncClient"``.
        make: Returns the routine to run, given the state of the client it runs on.

    Returns:
        The routine's result.
    """
    if build == HARNESS:
        return client._run(make(client._state))
    return run_built(kind, make, own=build == OWN)


def run_built(
    kind: str, make: Make[_T], *, own: bool, params: Mapping[str, str] | None = None
) -> _T:
    """Run a routine on a new client of ``kind``, closed afterwards.

    The client carries the synthetic ``Authorization`` header and is not marked logged in:
    the request path doesn't read the flag.

    Args:
        kind: ``"Client"`` or ``"AsyncClient"``.
        make: Returns the routine to run, given the new client's state.
        own: Give the client its own httpx2 client; otherwise one built here with httpx2's
            defaults, which doesn't follow redirects.
        params: Default query parameters of the caller-built httpx2 client.

    Returns:
        The routine's result.
    """
    if kind == "Client":
        return _run_sync(make, own=own, params=params)
    return asyncio.run(_run_async(make, own=own, params=params))


def _run_sync(make: Make[_T], *, own: bool, params: Mapping[str, str] | None) -> _T:
    if own:
        with Client() as client:
            client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
            return client._run(make(client._state))
    with httpx2.Client(params=params) as http, Client(http_client=http) as client:
        client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
        return client._run(make(client._state))


async def _run_async(make: Make[_T], *, own: bool, params: Mapping[str, str] | None) -> _T:
    if own:
        async with AsyncClient() as client:
            client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
            return await client._run(make(client._state))
    async with (
        httpx2.AsyncClient(params=params) as http,
        AsyncClient(http_client=http) as client,
    ):
        client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
        return await client._run(make(client._state))


def assert_no_secret(exc: BaseException, *also: str) -> None:
    """Assert the exception's message and ``args`` hold no planted value, nor any of ``also``."""
    text = " ".join([str(exc), *map(str, exc.args)])
    for value in (*SECRETS, *also):
        assert value not in text, f"{value!r} in {text!r}"


def assert_unchained(exc: BaseException) -> None:
    """Assert the exception chains no other exception, as cause or as context."""
    assert exc.__cause__ is None
    assert exc.__context__ is None
