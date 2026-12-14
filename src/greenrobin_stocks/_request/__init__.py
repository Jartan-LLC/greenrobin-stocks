"""The request path's package: its settings, construction hook and doc fragments.

It adds to ``Client``, ``AsyncClient`` and the package exports from this package
only. It fills the five names every slot has, which the composition (``_clients.py``) and
the package root read the same way in each slot:

- ``SyncMethods``: ``Client``'s methods from this slot.
- ``AsyncMethods``: ``AsyncClient``'s methods, each a coroutine with the name and the
  parameters of its ``SyncMethods`` twin.
- ``__all__``: the classes this slot exports from ``greenrobin_stocks`` (models,
  exceptions deriving from ``GreenrobinStocksError``, any other class), each bound here.
- ``construct``: called once with each new client's state, its ``timeout`` and its
  ``max_retries``, first of all the slots' hooks.
- ``CLIENT_DOC``: a section added to both clients' docstrings, or ``""``.

This slot alone also fills ``TIMEOUT_DOC`` and ``MAX_RETRIES_DOC``, since ``timeout`` and
``max_retries`` are its settings.
``greenrobin_stocks._core.seam`` states the rules each name follows.

The construction hook checks ``timeout`` and ``max_retries`` and registers the client's
``RequestSettings``: the timeout, the retry limit and the session hook, ``NO_SESSION_HOOK``
until the session side installs its own with ``install_session_hook``. ``SessionHook``,
``NO_SESSION_HOOK`` and ``install_session_hook`` are imported from here and are in no
``__all__``. The fragments state the limits ``settings.py`` holds.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

# Importing it adds the httpx2 record filter, once, when the slot is imported.
from greenrobin_stocks._request import recordfilter as recordfilter

# The routines an area's methods send through, imported from here; not exported.
from greenrobin_stocks._request.attempt import attempt_with as attempt_with
from greenrobin_stocks._request.attempt import build_request as build_request
from greenrobin_stocks._request.entries import read_document as read_document
from greenrobin_stocks._request.entries import request as request
from greenrobin_stocks._request.errors import (
    CancelAllError,
    ConnectionFailedError,
    IncompleteResponseError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.hooks import NO_SESSION_HOOK as NO_SESSION_HOOK
from greenrobin_stocks._request.hooks import SessionHook as SessionHook

# Not exported: ``paginate``; and ``is_robinhood_url`` with ``parsed_url``, or
# ``is_robinhood_link`` for a URL as text, which areas use to check a caller's URL before
# sending it the session's headers.
from greenrobin_stocks._request.hosts import is_robinhood_link as is_robinhood_link
from greenrobin_stocks._request.hosts import is_robinhood_url as is_robinhood_url
from greenrobin_stocks._request.hosts import parsed_url as parsed_url
from greenrobin_stocks._request.judge import response_body as response_body
from greenrobin_stocks._request.pagination import paginate as paginate
from greenrobin_stocks._request.settings import CLIENT_DOC as CLIENT_DOC
from greenrobin_stocks._request.settings import MAX_RETRIES as MAX_RETRIES
from greenrobin_stocks._request.settings import MAX_RETRIES_DOC as MAX_RETRIES_DOC
from greenrobin_stocks._request.settings import TIMEOUT_DOC as TIMEOUT_DOC
from greenrobin_stocks._request.settings import RequestSettings as RequestSettings
from greenrobin_stocks._request.settings import construct as construct
from greenrobin_stocks._request.settings import install_session_hook as install_session_hook
from greenrobin_stocks._request.settings import request_timeout as request_timeout

# The signed mode's value and types, for the routine that passes ``signed=``; not exported.
from greenrobin_stocks._request.signing import SignedMode as SignedMode
from greenrobin_stocks._request.signing import Signer as Signer
from greenrobin_stocks._request.signing import SigningInput as SigningInput

# A URL builder for the areas to share, imported from here; not exported.
from greenrobin_stocks._request.urls import user_profile_url as user_profile_url
from greenrobin_stocks._request.values import JSONValue as JSONValue

__all__: list[str] = [
    "CancelAllError",
    "ConnectionFailedError",
    "IncompleteResponseError",
    "RequestFailedError",
    "RequestRefusedError",
    "RequestTimeoutError",
    "RetryLaterError",
    "UnexpectedResponseError",
]


class SyncMethods(SyncCore):
    """The request path's methods on ``Client``."""


class AsyncMethods(AsyncCore):
    """The request path's methods on ``AsyncClient``, as coroutines."""
