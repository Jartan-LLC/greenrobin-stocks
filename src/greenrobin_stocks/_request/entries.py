"""The routines an area's methods send their requests through: one attempt, then the judge."""

from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request.attempt import attempt
from greenrobin_stocks._request.errors import RequestFailedError, unsent
from greenrobin_stocks._request.judge import document_result, json_result
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._request.signing import Signer
from greenrobin_stocks._request.values import FormData, JSONValue, Method, QueryParams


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
    non_json_ok: bool = False,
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
        non_json_ok: Take a 2xx body that isn't JSON as ``None``, as ``request`` takes it;
            ``request`` checks it goes with ``signer``.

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
    )
    value = json_result(
        response, method=method, url=url, empty_ok=method != "GET", non_json_ok=non_json_ok
    )
    return Answer(response.status_code, value)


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

    A failure of the POST after it was sent gets ``outcome`` as a note, capitalised and
    ended with a full stop: a 5xx, a read or write timeout, a dropped connection, a success
    status with a body that isn't JSON. A refusal with a 4xx status gets none, and nor does
    a failure before the connection was made or a failure of a request the session hook
    sends, such as a session renewal: the POST either wasn't sent yet or was answered 401.
    The error is otherwise the one ``request`` raises: its kind, message and attributes.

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
    try:
        return (
            yield from exchange(
                state, "POST", url, params=params, json=json, data=data, hooked=True
            )
        )
    except RequestFailedError as error:
        refused = (
            error.status is not None
            and HTTPStatus.BAD_REQUEST <= error.status < HTTPStatus.INTERNAL_SERVER_ERROR
        )
        if error.url == redacted_url(url) and not unsent(error) and not refused:
            error.add_note(f"{outcome[:1].upper()}{outcome[1:]}.")
        raise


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
    non_json_ok: bool = False,
) -> Routine[JSONValue | None]:
    """Send a GET, POST, PATCH or DELETE and return the decoded JSON answer.

    With ``signer`` (the signed mode, for the official Crypto Trading API) the request
    carries no ``Authorization`` and calls no session hook, whatever ``hooked`` says, so a
    401 is refused, not resent. Before each send, retries included, the request path calls
    ``signer(SigningInput(method, path, body, now))`` with the upper-case method, the path
    and query as sent (``"/api/v1/...?..."``), the body bytes as sent (``b""`` when none;
    a JSON body serialized once, when the send is built) and the client's clock's
    ``now()``, and adds the headers it returns to that send only. A redirect isn't followed:
    it raises ``RequestRefusedError`` with its 3XX status, and no hop is sent. Everything else
    is as for any request: the bound, the GET retry on 429 and 503, no POST resend, the
    ``User-Agent`` and ``headers``.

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
        signer: Signs each send, for the signed mode; ``None``, the default, sends the
            request with the client's login.
        non_json_ok: For the signed mode only (R-77): ``True`` takes a 2xx answer whose
            body isn't JSON, an empty one included, as success and returns ``None``, as a
            POST answered with no body does; a JSON body is still decoded, and a status
            outside 200 to 299 still raises. ``False``, the default, raises
            ``UnexpectedResponseError`` for such a body.

    Returns:
        The decoded answer; ``None`` for a POST, PATCH or DELETE answered with no body,
        and for a 2xx answer whose body isn't JSON when ``non_json_ok``.

    Raises:
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        RequestRefusedError: The final status is outside 200 to 299, a signed request's
            401, 403 and redirect included; ``body`` is the decoded JSON, else the text.
        UnexpectedResponseError: A body that isn't JSON, an empty body to a GET included,
            unless ``non_json_ok``; or a content encoding httpx2 can't decode.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        httpx2.InvalidURL: ``url`` with ``params`` can't be built into a URL; nothing is sent.
        ValueError: Both ``json`` and ``data`` are given, ``headers`` names
            ``Authorization`` or ``User-Agent``, or ``non_json_ok`` is given without
            ``signer``; nothing is sent.
    """
    if non_json_ok and signer is None:
        msg = "non_json_ok is for the signed mode: give a signer"
        raise ValueError(msg)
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
        non_json_ok=non_json_ok,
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
