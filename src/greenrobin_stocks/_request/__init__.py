"""The request path's slot: its exceptions, settings, construction hook and doc fragments.

It fills the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and
``CLIENT_DOC`` by the contract ``greenrobin_stocks._core.seam`` states, and alone also fills
``TIMEOUT_DOC`` and ``MAX_RETRIES_DOC``. Its ``construct`` takes the client's ``timeout`` and
``max_retries``, runs first of all the slots' hooks, and registers the client's
``RequestSettings``, whose session hook is ``NO_SESSION_HOOK`` until the sessions slot installs
its own with ``install_session_hook``.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore

# Importing it adds the httpx2 record filter, once, when the slot is imported.
from greenrobin_stocks._request import recordfilter as recordfilter

# The routines an area's methods send through, imported from here; not exported.
from greenrobin_stocks._request.attempt import (
    CLIENT_CLOSED as CLIENT_CLOSED,
    attempt_with as attempt_with,
    build_request as build_request,
)
from greenrobin_stocks._request.entries import read_document as read_document, request as request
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
from greenrobin_stocks._request.hooks import (
    NO_SESSION_HOOK as NO_SESSION_HOOK,
    SessionHook as SessionHook,
)

# Not exported: ``paginate``; and ``is_robinhood_url`` with ``parsed_url``, or
# ``is_robinhood_link`` for a URL as text, which areas use to check a caller's URL before
# sending it the session's headers.
from greenrobin_stocks._request.hosts import (
    is_robinhood_link as is_robinhood_link,
    is_robinhood_url as is_robinhood_url,
    parsed_url as parsed_url,
)
from greenrobin_stocks._request.judge import response_body as response_body
from greenrobin_stocks._request.pagination import paginate as paginate
from greenrobin_stocks._request.settings import (
    CLIENT_DOC as CLIENT_DOC,
    MAX_RETRIES as MAX_RETRIES,
    MAX_RETRIES_DOC as MAX_RETRIES_DOC,
    TIMEOUT_DOC as TIMEOUT_DOC,
    RequestSettings as RequestSettings,
    construct as construct,
    install_session_hook as install_session_hook,
    request_timeout as request_timeout,
)

# The signed mode's value and types, for the routine that passes ``signed=``; not exported.
from greenrobin_stocks._request.signing import (
    SignedMode as SignedMode,
    Signer as Signer,
    SigningInput as SigningInput,
)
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
