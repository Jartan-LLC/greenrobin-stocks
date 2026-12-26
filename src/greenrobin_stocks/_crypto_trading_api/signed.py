"""Signed requests to the official Crypto Trading API: what the reads and orders send through.

``signed_exchange``, ``signed_request`` and ``signed_pages`` send through the request path's
signed mode, which ``_request/signing.py`` states: each call builds one ``SignedMode`` holding
its signer, ``SIGNED_PAGE_HOST`` and ``SIGNED_PATH_PREFIX``. The signer adds the headers the
official API requires: ``x-api-key``, ``x-timestamp`` (whole Unix seconds from the send's
``now``) and ``x-signature`` (the standard base64 of the Ed25519 signature over the API key,
the timestamp, the path with its query, the method and the body bytes, joined with no
separator). The signer reads no clock and keeps nothing between sends. ``sign_caller_request``
signs a request a caller sends, at the client's clock, sending nothing;
``signed_post_noting_outcome`` sends a POST that notes a failure Robinhood may have acted on.

Each entry point takes ``path`` as ``object``: the raw methods pass a caller's value through as
given, so ``checked_path``'s runtime ``TypeError`` is the guard pyright can't be, and the type
says so. ``routes`` holds the host and the path rules.

Package-private: in no ``__all__``.
"""

import base64
from collections.abc import Mapping
from typing import TypeVar

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto_trading_api.errors import (
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
)
from greenrobin_stocks._crypto_trading_api.keys import CryptoApiKeys, CryptoTradingApiState
from greenrobin_stocks._crypto_trading_api.routes import (
    SIGNED_PAGE_HOST,
    SIGNED_PATH_PREFIX,
    CheckedUrl,
    checked_path,
    checked_url,
)
from greenrobin_stocks._request import (
    JSONValue,
    RequestRefusedError,
    SignedMode,
    Signer,
    SigningInput,
    paginate,
    parsed_url,
)
from greenrobin_stocks._request.entries import Answer, exchange, noting_outcome
from greenrobin_stocks._request.pagination import is_signed_link
from greenrobin_stocks._request.values import Method, QueryParams

_T = TypeVar("_T")

_UNAUTHORIZED = 401
# The only verbs Robinhood's spec uses.
_SIGNED_METHODS: tuple[Method, ...] = ("GET", "POST")


def _signer(state: ClientState) -> Signer:
    """Read the client's keys once and return the signer for this call.

    Raises:
        CryptoApiKeysMissingError: The client holds no keys.
    """
    keys = state.get(CryptoTradingApiState).keys
    if keys is None:
        raise CryptoApiKeysMissingError
    return lambda signing: _signed_headers(keys, signing)


def _signed_mode(state: ClientState) -> SignedMode:
    """Return this call's signed mode: the client's signer, the official host and prefix.

    Raises:
        CryptoApiKeysMissingError: The client holds no keys.
    """
    return SignedMode(signer=_signer(state), host=SIGNED_PAGE_HOST, path_prefix=SIGNED_PATH_PREFIX)


def next_page_path(state: ClientState, link: object) -> str | None:
    """Return the path a page read alone leads to through its ``next`` link, or ``None``.

    The link is followed only when ``is_signed_link`` accepts it under this call's signed
    mode, the rule ``paginate`` applies to every later page, and its own text from the first
    ``/`` after its ``//`` passes ``checked_path``, the guard every signed entry point runs.
    That text is what is returned: the page is read at ``OFFICIAL_HOST`` plus it.

    Raises:
        CryptoApiKeysMissingError: The client holds no keys.
    """
    if not isinstance(link, str):
        return None
    parsed = parsed_url(link)
    if parsed is None or not is_signed_link(parsed, _signed_mode(state)):
        return None
    _, slash, after_slash = link.partition("//")[2].partition("/")
    try:
        return checked_path(slash + after_slash)
    except ValueError:
        return None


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
        ValueError: ``path`` breaks a rule of ``checked_path``, or ``method`` is neither ``"GET"``
            nor ``"POST"``.
        CryptoApiKeysMissingError: The client holds no keys.
    """
    checked = checked_path(path)
    if not isinstance(method, str):
        msg = f"method must be a str, not {type(method).__name__}"
        raise TypeError(msg)
    # A plain copy, as checked_path takes of the path: a subclass's own equality can't pass it.
    verb = str.__str__(method)
    if verb not in _SIGNED_METHODS:
        msg = "method must be 'GET' or 'POST', in capitals"
        raise ValueError(msg)
    if isinstance(body, str):
        # str's own encode, as for the path: a subclass's could sign other bytes than its text.
        content = str.encode(body, "utf-8")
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
        ValueError: ``path`` breaks a rule of ``checked_path``; nothing is sent.
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered 401; nothing is resent.
        RequestRefusedError: Any other status outside 200 to 299.
        UnexpectedResponseError: As ``request`` raises it, so not for a 2xx ``text/plain``
            body that isn't JSON when ``plain_text_ok``.
        RequestTimeoutError: As ``request`` raises it.
        ConnectionFailedError: As ``request`` raises it.
    """
    url = checked_url(path)
    return (
        yield from _signed_send(
            state, method, url, params=params, json=json, plain_text_ok=plain_text_ok
        )
    )


def _signed_send(  # noqa: PLR0913 -- signed_exchange's parts, with the URL it built
    state: ClientState,
    method: Method,
    url: CheckedUrl,
    *,
    params: QueryParams | None,
    json: JSONValue | None,
    plain_text_ok: bool,
) -> Routine[Answer]:
    """Send ``signed_exchange``'s request to ``url``.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL ``checked_url`` built.
        params: As ``signed_exchange`` takes it.
        json: As ``signed_exchange`` takes it.
        plain_text_ok: As ``signed_exchange`` takes it.

    Raises:
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered 401; nothing is resent.
        RequestFailedError: As ``signed_exchange`` raises it.
    """
    signed = _signed_mode(state)
    sent = exchange(
        state,
        method,
        url,
        params=params,
        json=json,
        data=None,
        signed=signed,
        plain_text_ok=plain_text_ok,
    )
    return (yield from _keys_checked(sent))


def signed_request(
    state: ClientState, method: Method, path: object, *, params: QueryParams | None = None
) -> Routine[JSONValue | None]:
    """Send one signed request with no body as ``signed_exchange`` does; return its answer.

    Raises:
        TypeError: ``path`` isn't a ``str``; nothing is sent.
        ValueError: ``path`` breaks a rule of ``checked_path``; nothing is sent.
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
        ValueError: ``path`` breaks a rule of ``checked_path``; nothing is sent.
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        CryptoApiKeysRefusedError: Robinhood answered a page 401; nothing is resent.
        RequestRefusedError: Any other status outside 200 to 299, for any page.
        UnexpectedResponseError: As ``paginate`` raises it.
        RequestTimeoutError: As ``paginate`` raises it.
        ConnectionFailedError: As ``paginate`` raises it.
    """
    url = checked_url(path)
    signed = _signed_mode(state)
    pages = paginate(state, url, params=params, signed=signed)
    return (yield from _keys_checked(pages))


def signed_post_noting_outcome(
    state: ClientState,
    path: object,
    *,
    json: JSONValue | None,
    outcome: str,
    plain_text_ok: bool,
) -> Routine[Answer]:
    """Send a signed POST as ``signed_exchange`` does; note a failure Robinhood may have acted on.

    ``plain_text_ok`` is as ``signed_exchange`` takes it. The note is ``outcome``, added as
    ``noting_outcome`` adds it.

    Raises:
        TypeError: ``path`` isn't a ``str``; nothing is sent.
        ValueError: ``path`` breaks a rule of ``checked_path``; nothing is sent.
        CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
        RequestFailedError: As ``signed_exchange`` raises it, with the note on a failure that
            ``noting_outcome`` notes.
    """
    # One URL for the send and the note's match: were they built apart, a difference between them
    # would drop the note silently.
    url = checked_url(path)
    sent = _signed_send(state, "POST", url, params=None, json=json, plain_text_ok=plain_text_ok)
    return (yield from noting_outcome(sent, url, outcome))
