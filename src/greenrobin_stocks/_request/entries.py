"""The routines an area's methods send their requests through: one attempt, then the judge."""

from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import TypeVar

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request.attempt import attempt
from greenrobin_stocks._request.errors import RequestFailedError, unsent
from greenrobin_stocks._request.judge import document_result, json_result
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._request.signing import Signer
from greenrobin_stocks._request.values import FormData, JSONValue, Method, QueryParams

_T = TypeVar("_T")

# A request timeout or a conflict may answer a POST Robinhood had already taken.
_MAY_HAVE_ACTED_4XX = (HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.CONFLICT)


@dataclass(frozen=True)
class Answer:
    """A judged answer: its final status and decoded value."""

    status: int
    value: JSONValue | None


def exchange(  # noqa: PLR0913 -- request's parameters, passed through
    state: ClientState,
    method: Method,
    url: str,
    *,
    params: QueryParams | None,
    json: JSONValue | None,
    data: FormData | None,
    hooked: bool,
    headers: Mapping[str, str] | None = None,
    signer: Signer | None = None,
    authorized: bool = True,
    plain_text_ok: bool = False,
) -> Routine[Answer]:
    """Do what ``request`` does, keeping the final status beside the value.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        hooked: Whether the session hook runs around this request.
        headers: This request's own headers, as ``request`` takes them.
        signer: Signs each send, as ``request`` takes it.
        authorized: Whether the request carries ``Authorization``, as ``request`` takes it.
        plain_text_ok: Take a 2xx ``text/plain`` body that isn't JSON as ``None``, as
            ``request`` takes it.

    Raises:
        ValueError: As ``request`` raises it; nothing is sent.
    """
    response = yield from attempt(
        state,
        method,
        url,
        params=params,
        json=json,
        data=data,
        hooked=hooked,
        headers=headers,
        signer=signer,
        authorized=authorized,
    )
    value = json_result(
        response, method=method, url=url, empty_ok=method != "GET", plain_text_ok=plain_text_ok
    )
    return Answer(response.status_code, value)


def noting_outcome(routine: Routine[_T], url: str, outcome: str) -> Routine[_T]:
    """Run a POST's routine; a failure Robinhood may have acted on carries ``outcome`` as a note.

    The note goes on a ``RequestFailedError`` about ``url`` once the POST was sent, except a 4xx
    refusal other than 408 or 409, 429 included: a 408 or a 409 may answer a request Robinhood
    took, so it gets the note. A failure before the connection was made, or of another request,
    such as a session renewal the hook sends, gets none: the POST wasn't sent yet or was answered
    401. The note is ``outcome`` capitalised, with a full stop; the error is raised again
    unchanged otherwise.

    Args:
        routine: The POST's routine, not yet started, so its input checks run inside this step.
        url: The URL the routine was given, which the failure names redacted.
        outcome: What Robinhood may have done, a lowercase clause with no full stop.

    Returns:
        What ``routine`` returns.

    Raises:
        RequestFailedError: ``routine``'s, unchanged but for the note.
    """
    try:
        return (yield from routine)
    except RequestFailedError as error:
        refused = (
            error.status is not None
            and HTTPStatus.BAD_REQUEST <= error.status < HTTPStatus.INTERNAL_SERVER_ERROR
            and error.status not in _MAY_HAVE_ACTED_4XX
        )
        if error.url == redacted_url(url) and not unsent(error) and not refused:
            error.add_note(f"{outcome[:1].upper()}{outcome[1:]}.")
        raise


def post_noting_outcome(  # noqa: PLR0913 -- the request's parts a POST takes, plus the outcome
    state: ClientState,
    url: str,
    *,
    params: QueryParams | None = None,
    json: JSONValue | None = None,
    data: FormData | None = None,
    outcome: str,
) -> Routine[Answer]:
    """Send one hooked POST; a failure Robinhood may have acted on carries ``outcome`` as a note.

    It runs through ``noting_outcome``, whose docstring says which failures get the note.

    Args:
        state: The client's state.
        url: The URL to POST to; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        outcome: What Robinhood may have done, a lowercase clause with no full stop.

    Returns:
        The judged answer.

    Raises:
        RequestFailedError: The request path's, unchanged but for the note.
        ValueError: Both ``json`` and ``data`` are given; nothing is sent.
    """
    return (
        yield from noting_outcome(
            exchange(state, "POST", url, params=params, json=json, data=data, hooked=True),
            url,
            outcome,
        )
    )


def request(  # noqa: PLR0913 -- the request's parts, each a keyword an area may pass
    state: ClientState,
    method: Method,
    url: str,
    *,
    params: QueryParams | None = None,
    json: JSONValue | None = None,
    data: FormData | None = None,
    hooked: bool = True,
    headers: Mapping[str, str] | None = None,
    signer: Signer | None = None,
    authorized: bool = True,
    plain_text_ok: bool = False,
) -> Routine[JSONValue | None]:
    """Send a GET, POST, PATCH or DELETE and return the decoded JSON answer.

    With ``signer``, the request is sent in the signed mode, for the official Crypto Trading
    API, as ``signing.py`` states it; ``SigningInput`` says what the signer is given.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        hooked: Whether the session hook runs around this request.
        headers: This request's own headers, sent on each of its sends beside the package
            headers, each replacing a package header of that name; not ``Authorization``
            or ``User-Agent``, in any letter case.
        signer: Signs each send, for the signed mode; ``None``, the default, sends it
            unsigned, with the client's login unless ``authorized`` is False.
        authorized: Whether the request carries ``Authorization``; ``False`` sends none,
            neither the client's login nor a default header of its httpx2 client. A signed
            request carries none, whatever ``authorized`` is.
        plain_text_ok: Take a 2xx ``text/plain`` body that isn't JSON, an empty one
            included, as success and return ``None``; any other body that isn't JSON still
            raises ``UnexpectedResponseError``.

    Returns:
        The decoded answer; ``None`` for a POST, PATCH or DELETE answered with no body, or
        as ``plain_text_ok`` says.

    Raises:
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        RequestRefusedError: The final status is outside 200 to 299, a signed request's
            401, 403 and redirect included; ``body`` is the decoded JSON, else the text.
        UnexpectedResponseError: A body that isn't JSON, an empty body to a GET included,
            unless it is ``text/plain`` and ``plain_text_ok``; or a content encoding httpx2
            can't decode.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        httpx2.InvalidURL: ``url`` with ``params`` can't be built into a URL; nothing is sent.
        ValueError: Both ``json`` and ``data`` are given, ``headers`` names ``Authorization``
            or ``User-Agent`` in any letter case, or ``authorized`` is False on a hooked
            request without ``signer``; nothing is sent.
    """
    answer = yield from exchange(
        state,
        method,
        url,
        params=params,
        json=json,
        data=data,
        hooked=hooked,
        headers=headers,
        signer=signer,
        authorized=authorized,
        plain_text_ok=plain_text_ok,
    )
    return answer.value


def read_document(
    state: ClientState, url: str, *, params: QueryParams | None = None, hooked: bool = True
) -> Routine[bytes]:
    """Read a document with a GET and return its bytes, undecoded.

    Args:
        state: The client's state.
        url: The document's URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        hooked: Whether the session hook runs around this request.

    Returns:
        The answer's body, as sent.

    Raises:
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        RequestRefusedError: The final status is outside 200 to 299.
        UnexpectedResponseError: httpx2 couldn't decode the answer's content encoding.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        httpx2.InvalidURL: ``url`` with ``params`` can't be built into a URL; nothing is sent.
    """
    response = yield from attempt(
        state, "GET", url, params=params, json=None, data=None, hooked=hooked
    )
    return document_result(response, method="GET", url=url)
