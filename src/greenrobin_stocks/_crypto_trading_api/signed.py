"""Signed requests to the official Crypto Trading API: what the reads and orders send through.

``signed_exchange``, ``signed_request`` and ``signed_pages`` send through the request path's
signed mode, which ``_request/signing.py`` states. The signer here adds the headers the
official API requires: ``x-api-key``, ``x-timestamp`` (whole Unix seconds from the send's
``now``) and ``x-signature`` (the standard base64 of the Ed25519 signature over the API key,
the timestamp, the path with its query, the method and the body bytes, joined with no
separator). It reads no clock and keeps nothing between sends. ``sign_caller_request`` signs a
request a caller sends, at the client's clock, sending nothing; ``signed_post_noting_outcome``
sends a POST that notes a failure Robinhood may have acted on.

Each entry point takes ``path`` as ``object``: the raw methods pass a caller's value through as
given, so ``_checked_path``'s runtime ``TypeError`` is the guard pyright can't be, and the type
says so.

Package-private: in no ``__all__``.
"""

import base64
import string
from collections.abc import Mapping
from typing import NewType, TypeVar

import httpx2

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto_trading_api.errors import (
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
)
from greenrobin_stocks._crypto_trading_api.keys import CryptoApiKeys, CryptoTradingApiState
from greenrobin_stocks._request import (
    JSONValue,
    RequestRefusedError,
    Signer,
    SigningInput,
    paginate,
)
from greenrobin_stocks._request.entries import Answer, exchange, noting_outcome
from greenrobin_stocks._request.signing import SIGNED_PAGE_HOST
from greenrobin_stocks._request.values import Method, QueryParams

_T = TypeVar("_T")

OFFICIAL_HOST = f"https://{SIGNED_PAGE_HOST}"

# Without its leading slash a path would join onto the host name, sending the keys elsewhere.
_PATH_PREFIX = "/api/"
_UNAUTHORIZED = 401
# The only verbs Robinhood's spec uses.
_SIGNED_METHODS = ("GET", "POST")
# The only characters a route may hold, before its query. With no '%' among them, no encoding
# reaches a server that may decode it into a separator, a path parameter or a '.' segment.
_ROUTE_CHARACTERS = frozenset(string.ascii_letters + string.digits + "-._~/")

# A URL on OFFICIAL_HOST whose path passed _checked_path. Only _checked_url makes one, so pyright
# refuses a URL that skipped the check where a signed send takes it: the check is what keeps the
# keys on the official host.
_CheckedUrl = NewType("_CheckedUrl", str)


def _checked_path(path: object) -> str:
    r"""Return ``path`` once it is an official API path that stays under ``/api/`` when sent.

    The rules, in order: a ``str``; starting ``/api/``; visible ASCII with no ``#``; holding
    only ASCII letters, digits, ``-``, ``.``, ``_``, ``~`` and ``/`` before its ``?``, so no
    percent-encoding there; no ``.`` or ``..`` segment before its ``?``; and still starting
    ``/api/`` once httpx2 builds it on ``OFFICIAL_HOST``. No message holds the path: its query
    may hold an account number. The rules run on a plain ``str`` copy of ``path``, which is what
    is returned, so callers send that copy and a subclass's own methods take no part.

    Raises:
        TypeError: ``path`` isn't a ``str``.
        ValueError: ``path`` breaks another rule.
    """
    if not isinstance(path, str):
        msg = f"path must be a str, not {type(path).__name__}"
        raise TypeError(msg)
    # A plain copy: a subclass's own methods could show the checks other text than is sent.
    path = str.__str__(path)
    if not path.startswith(_PATH_PREFIX):
        msg = "path must be the official API's path, starting /api/"
        raise ValueError(msg)
    if not all("!" <= char <= "~" and char != "#" for char in path):
        msg = "path must be visible ASCII with no '#'"
        raise ValueError(msg)
    route = path.partition("?")[0]
    if not _ROUTE_CHARACTERS.issuperset(route):
        msg = "path must hold only ASCII letters, digits, '-', '.', '_', '~' and '/' before its '?'"
        raise ValueError(msg)
    if any(segment in {".", ".."} for segment in route.split("/")):
        msg = "path must have no '.' or '..' segment"
        raise ValueError(msg)
    # The rules above are what httpx2 normalizes today; this catches one a later httpx2 adds.
    try:
        built = httpx2.URL(OFFICIAL_HOST + path).raw_path
    except httpx2.InvalidURL:
        msg = "path can't be built into a URL"
        raise ValueError(msg) from None
    if not built.startswith(_PATH_PREFIX.encode("ascii")):
        msg = "path must still start /api/ once normalized"
        raise ValueError(msg)
    return path


def _checked_url(path: object) -> _CheckedUrl:
    """Return ``OFFICIAL_HOST`` plus ``path``, once ``_checked_path`` passes ``path``.

    Raises:
        TypeError: As ``_checked_path`` raises it.
        ValueError: As ``_checked_path`` raises it.
    """
    return _CheckedUrl(OFFICIAL_HOST + _checked_path(path))


def _signer(state: ClientState) -> Signer:
    """Read the client's keys once and return the signer for this call.

    Raises:
        CryptoApiKeysMissingError: The client holds no keys.
    """
    keys = state.get(CryptoTradingApiState).keys
    if keys is None:
        raise CryptoApiKeysMissingError
    return lambda signing: _signed_headers(keys, signing)


def sign_caller_request(
    state: ClientState, method: object, path: object, body: object
) -> dict[str, str]:
    """Sign one request a caller sends, at the client's clock; nothing is sent.

    ``method``, ``path`` exactly as given and ``body`` are signed with the client's keys, read
    once, at ``state.clock.now()``: the request path's own signer, over the input it would build.
    The path is checked first, so no message ever holds it, even when the arguments are swapped.

    Returns:
        ``x-api-key``, ``x-timestamp`` and ``x-signature``.

    Raises:
        TypeError: ``path`` or ``method`` isn't a ``str``, or ``body`` is neither ``bytes`` nor
            ``str``.
        ValueError: ``path`` breaks a rule of ``_checked_path``, or ``method`` is neither ``"GET"``
            nor ``"POST"``.
        CryptoApiKeysMissingError: The client holds no keys.
    """
    checked = _checked_path(path)
    if not isinstance(method, str):
        msg = f"method must be a str, not {type(method).__name__}"
        raise TypeError(msg)
    # A plain copy, as _checked_path takes of the path: a subclass's own equality can't pass it.
    verb = str.__str__(method)
    if verb not in _SIGNED_METHODS:
        msg = "method must be 'GET' or 'POST', in capitals"
        raise ValueError(msg)
    if isinstance(body, str):
        content = body.encode("utf-8")
    elif isinstance(body, bytes):
        content = body
    else:
        msg = f"body must be bytes or str, not {type(body).__name__}"
        raise TypeError(msg)
    signer = _signer(state)
    return dict(signer(SigningInput(verb, checked, content, state.clock.now())))


def _signed_headers(keys: CryptoApiKeys, signing: SigningInput) -> Mapping[str, str]:
    timestamp = str(int(signing.now))
    message = (keys.api_key + timestamp + signing.path + signing.method).encode("utf-8")
    signature = keys.signing_key.sign(message + signing.body).signature
    return {
        "x-api-key": keys.api_key,
        "x-timestamp": timestamp,
        "x-signature": base64.b64encode(signature).decode("ascii"),
    }


def _keys_checked(routine: Routine[_T]) -> Routine[_T]:
    """Run ``routine``, raising its 401 refusal as ``CryptoApiKeysRefusedError``.

    Raises:
        CryptoApiKeysRefusedError: ``routine`` raised a ``RequestRefusedError`` with status
            401.
    """
    try:
        result = yield from routine
    except RequestRefusedError as error:
        if error.status != _UNAUTHORIZED:
            raise
        refused = error
    else:
        return result
    # Raised once the handler has exited, so the refusal chains nothing.
    raise CryptoApiKeysRefusedError(
        method=refused.method, url=refused.url, status=refused.status, body=refused.body
    )


def signed_exchange(  # noqa: PLR0913 -- the request's parts, each a keyword a caller may pass
    state: ClientState,
    method: Method,
    path: object,
    *,
    params: QueryParams | None = None,
    json: JSONValue | None = None,
    plain_text_ok: bool = False,
) -> Routine[Answer]:
    """Send one signed request to ``OFFICIAL_HOST + path``; return its status and answer.

    The keys are read once, before anything is sent, and sign every send of the call,
    retries included. Otherwise the request is sent as ``request`` sends one.

    Args:
        state: The client's state.
        method: The HTTP method.
        path: The operation's path, starting ``/api/``; its own query is kept.
        params: Query parameters, each replacing a key of the path's own query.
        json: A body sent as JSON.
        plain_text_ok: As ``request`` takes it: ``True`` takes a 2xx ``text/plain`` answer
            whose body isn't JSON as success; ``False``, the default, raises for it.

    Returns:
        The final status and the decoded answer, ``None`` for a POST, PATCH or DELETE
        answered with no body, and for a 2xx ``text/plain`` answer whose body isn't JSON
        when ``plain_text_ok``.

    Raises:
        TypeError: ``path`` isn't a ``str``; nothing is sent.
        ValueError: ``path`` breaks a rule of ``_checked_path``; nothing is sent.
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered 401; nothing is resent.
        RequestRefusedError: Any other status outside 200 to 299.
        UnexpectedResponseError: As ``request`` raises it, so not for a 2xx ``text/plain``
            body that isn't JSON when ``plain_text_ok``.
        RequestTimeoutError: As ``request`` raises it.
        ConnectionFailedError: As ``request`` raises it.
    """
    url = _checked_url(path)
    return (
        yield from _signed_send(
            state, method, url, params=params, json=json, plain_text_ok=plain_text_ok
        )
    )


def _signed_send(  # noqa: PLR0913 -- signed_exchange's parts, with the URL it built
    state: ClientState,
    method: Method,
    url: _CheckedUrl,
    *,
    params: QueryParams | None,
    json: JSONValue | None,
    plain_text_ok: bool,
) -> Routine[Answer]:
    """Send ``signed_exchange``'s request to ``url``.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL ``_checked_url`` built.
        params: As ``signed_exchange`` takes it.
        json: As ``signed_exchange`` takes it.
        plain_text_ok: As ``signed_exchange`` takes it.

    Raises:
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered 401; nothing is resent.
        RequestFailedError: As ``signed_exchange`` raises it.
    """
    signer = _signer(state)
    sent = exchange(
        state,
        method,
        url,
        params=params,
        json=json,
        data=None,
        hooked=False,
        signer=signer,
        plain_text_ok=plain_text_ok,
    )
    return (yield from _keys_checked(sent))


def signed_request(
    state: ClientState, method: Method, path: object, *, params: QueryParams | None = None
) -> Routine[JSONValue | None]:
    """Send one signed request with no body as ``signed_exchange`` does; return its answer.

    Raises:
        TypeError: ``path`` isn't a ``str``; nothing is sent.
        ValueError: ``path`` breaks a rule of ``_checked_path``; nothing is sent.
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered 401; nothing is resent.
        RequestRefusedError: Any other status outside 200 to 299.
        UnexpectedResponseError: As ``signed_exchange`` raises it.
        RequestTimeoutError: As ``signed_exchange`` raises it.
        ConnectionFailedError: As ``signed_exchange`` raises it.
    """
    answer = yield from signed_exchange(state, method, path, params=params)
    return answer.value


def signed_pages(
    state: ClientState, path: object, *, params: QueryParams | None = None
) -> Routine[list[JSONValue]]:
    """Read every page from ``OFFICIAL_HOST + path`` on, signed, following ``next`` links.

    Each page's request is signed over its own path and query, and ``next`` links are
    followed as ``paginate`` follows a signed read's. The keys are read once, before
    anything is sent.

    Args:
        state: The client's state.
        path: The first page's path, starting ``/api/``.
        params: The first page's query parameters.

    Returns:
        Every page's ``results`` items, in page order.

    Raises:
        TypeError: ``path`` isn't a ``str``; nothing is sent.
        ValueError: ``path`` breaks a rule of ``_checked_path``; nothing is sent.
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered a page 401; nothing is resent.
        RequestRefusedError: Any other status outside 200 to 299, for any page.
        UnexpectedResponseError: As ``paginate`` raises it.
        RequestTimeoutError: As ``paginate`` raises it.
        ConnectionFailedError: As ``paginate`` raises it.
    """
    url = _checked_url(path)
    signer = _signer(state)
    pages = paginate(state, url, params=params, hooked=False, signer=signer)
    return (yield from _keys_checked(pages))


def signed_post_noting_outcome(
    state: ClientState, path: object, *, json: JSONValue | None, outcome: str
) -> Routine[Answer]:
    """Send a signed POST as ``signed_exchange`` does; note a failure Robinhood may have acted on.

    A 2xx ``text/plain`` answer that isn't JSON is taken as ``None`` (``plain_text_ok``). The note
    is ``outcome``, added as ``noting_outcome`` adds it.

    Raises:
        TypeError: ``path`` isn't a ``str``; nothing is sent.
        ValueError: ``path`` breaks a rule of ``_checked_path``; nothing is sent.
        RequestFailedError: As ``signed_exchange`` raises it, with the note on a failure that
            ``noting_outcome`` notes.
    """
    # One URL for the send and the note's match: were they built apart, a difference between them
    # would drop the note silently.
    url = _checked_url(path)
    sent = _signed_send(state, "POST", url, params=None, json=json, plain_text_ok=True)
    return (yield from noting_outcome(sent, url, outcome))
