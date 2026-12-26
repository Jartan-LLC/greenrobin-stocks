"""The routines an area's methods send their requests through: one attempt, then the judge."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import TypeVar

from greenrobin_stocks._core import REPORT_ANSWER, ClientState, Routine
from greenrobin_stocks._models.errors import UnreadableFieldError
from greenrobin_stocks._request.attempt import attempt
from greenrobin_stocks._request.errors import RequestFailedError, UnexpectedResponseError, unsent
from greenrobin_stocks._request.judge import document_result, json_result
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._request.signing import SignedMode
from greenrobin_stocks._request.values import FormData, JSONValue, Method, QueryParams

_T = TypeVar("_T")
_R = TypeVar("_R")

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
    hooked: bool = True,
    headers: Mapping[str, str] | None = None,
    signed: SignedMode | None = None,
    authorized: bool = True,
    plain_text_ok: bool = False,
) -> Routine[Answer]:
    """Do what ``request`` does, keeping the final status beside the value.

    With ``signed``, the request is sent in the signed mode, for the official Crypto Trading
    API, as ``signing.py`` states it; ``SigningInput`` says what the mode's signer is given.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        hooked: Whether the session hook runs around this request; a signed request calls
            none, whatever this says.
        headers: This request's own headers, as ``request`` takes them.
        signed: The signed mode; ``None``, the default, sends the request unsigned, with the
            client's login unless ``authorized`` is False.
        authorized: Whether the request carries ``Authorization``, as ``request`` takes it.
            A signed request carries none, whatever ``authorized`` is.
        plain_text_ok: Take a 2xx ``text/plain`` body that isn't JSON, an empty one
            included, as success and return ``None`` as the value; any other body that isn't
            JSON still raises ``UnexpectedResponseError``.

    Raises:
        RetryLaterError: As ``request`` raises it.
        RequestRefusedError: As ``request`` raises it, a signed request's 401, 403 and
            redirect included.
        UnexpectedResponseError: As ``request`` raises it, except for a 2xx ``text/plain``
            body when ``plain_text_ok``.
        RequestTimeoutError: As ``request`` raises it.
        ConnectionFailedError: As ``request`` raises it.
        httpx2.InvalidURL: As ``request`` raises it; nothing is sent.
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
        signed=signed,
        authorized=authorized,
    )
    value = json_result(
        response, method=method, url=url, empty_ok=method != "GET", plain_text_ok=plain_text_ok
    )
    return Answer(response.status_code, value)


# Each outcome is a lowercase clause with no full stop, the start of the note: ``noting_outcome``
# capitalises it and adds one, and ``unreadable_detail`` puts it after a semicolon. An order
# placement's POST, and a bank deposit's or withdrawal's, extends its outcome with
# ``outcome_with_ref_id`` through ``post_with_ref_id``.
PLACED_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    "before placing it again"
)
CANCEL_OUTCOME = (
    "the cancel may have been accepted, so read the order back before cancelling it again"
)


def outcome_with_ref_id(outcome: str, ref_id: str) -> str:
    """Return ``outcome`` naming the ``ref_id`` its POST was sent with, still a clause.

    Args:
        outcome: What Robinhood may have done, a clause with no full stop.
        ref_id: The ``ref_id`` the POST carried.

    Returns:
        ``<outcome>; its ref_id is <ref_id>``.

    >>> outcome_with_ref_id("the order may have been placed", "1b4e28ba-2fa1-41d2-883f-0016d3cca427")
    'the order may have been placed; its ref_id is 1b4e28ba-2fa1-41d2-883f-0016d3cca427'
    """
    return f"{outcome}; its ref_id is {ref_id}"


def unreadable_detail(record: str, reason: str, outcome: str | None) -> str:
    """Return the detail of the error for a POST's success reply that can't be read as ``record``.

    Args:
        record: What the reply should hold, with its article, such as ``"an order"``.
        reason: Why it can't be read.
        outcome: What Robinhood may have done and what to read before trying again, ending
            the message; ``None`` ends the detail at the reason.

    Returns:
        ``the reply can't be read as <record> (<reason>)``, then with ``outcome`` the report
        clause and ``<outcome>``, so the clause comes before what the caller must act on.

    >>> unreadable_detail("an order", "it has no id", None)
    "the reply can't be read as an order (it has no id)"
    """
    detail = f"the reply can't be read as {record} ({reason})"
    return detail if outcome is None else f"{detail}; {REPORT_ANSWER}; {outcome}"


def unreadable_reply(
    answer: Answer, *, url: str, record: str, reason: str, outcome: str | None
) -> UnexpectedResponseError:
    """Return the error for a POST's success reply that can't be read as ``record``.

    Args:
        answer: The POST's judged answer; ``status`` and ``body`` are its status and value.
        url: The URL the POST was sent to.
        record: What the reply should hold, with its article, such as ``"an order"``.
        reason: Why it can't be read.
        outcome: What Robinhood may have done and what to read before trying again, ending
            the message; ``None`` ends it at the reason.

    Returns:
        An ``UnexpectedResponseError`` whose detail ``unreadable_detail`` writes.
    """
    return UnexpectedResponseError(
        method="POST",
        url=url,
        status=answer.status,
        body=answer.value,
        detail=unreadable_detail(record, reason, outcome),
    )


def reply_record(  # noqa: PLR0913 -- the reply, how to read it, and the error's three parts
    answer: Answer,
    builder: Callable[[JSONValue | None], _R],
    record_id: Callable[[_R], str | None],
    *,
    url: str,
    record: str,
    outcome: str | None,
) -> _R:
    """Read a POST's success reply as a record with an id.

    Robinhood may have acted on the POST, so a reply that isn't one is a request failure,
    which a caller handling ``RequestFailedError`` already checks before trying again, not an
    ``UnreadableFieldError``. A JSON object with no id, such as an error message sent with a
    success status, would build a record of ``None`` fields; it isn't one, so it is refused
    too. A caller that returns ``None`` for a reply with no body decides that first.

    Args:
        answer: The POST's judged answer.
        builder: Builds the record from the reply's value.
        record_id: The built record's id.
        url: The URL the POST was sent to.
        record: What the reply should hold, with its article, such as ``"an order"``.
        outcome: As ``unreadable_reply`` takes it.

    Returns:
        The record ``builder`` built.

    Raises:
        UnexpectedResponseError: The reply has no body, ``builder`` refuses it (chained from
            its ``UnreadableFieldError``), or the record's id is ``None`` or empty; ``body`` is
            the reply as received.
    """
    if answer.value is None:
        raise unreadable_reply(
            answer, url=url, record=record, reason="it has no body", outcome=outcome
        )
    try:
        built = builder(answer.value)
    except UnreadableFieldError as error:
        # The unexpected answer holds the same report clause, so it is said once. The suffix is
        # matched rather than kept apart in a private attribute, which every pickle and copy of
        # an ``UnreadableFieldError`` would carry for this one caller.
        reason = str(error).removesuffix(f"; {REPORT_ANSWER}")
        raise unreadable_reply(
            answer, url=url, record=record, reason=reason, outcome=outcome
        ) from error
    if not record_id(built):
        raise unreadable_reply(
            answer, url=url, record=record, reason="it has no id", outcome=outcome
        )
    return built


def noting_outcome(
    routine: Routine[_T], url: str, outcome: str, *, ref_id: str | None = None
) -> Routine[_T]:
    """Run a POST's routine; a failure Robinhood may have acted on carries ``outcome`` as a note.

    The note goes on a ``RequestFailedError`` about ``url`` once the POST was sent, except a 4xx
    refusal other than 408 or 409, 429 included: a 408 or a 409 may answer a request Robinhood
    took, so it gets the note. A failure before the connection was made, or of another request,
    such as a session renewal the hook sends, gets none: the POST wasn't sent yet or was answered
    401. The note is ``outcome`` capitalised, with a full stop; the error is raised again
    unchanged otherwise. With ``ref_id``, the noted error's note is built from
    ``outcome_with_ref_id`` and its ``ref_id`` is set, so the two go together.

    Args:
        routine: The POST's routine, not yet started, so its input checks run inside this step.
        url: The URL the routine was given, which the failure names redacted.
        outcome: What Robinhood may have done, a clause with no full stop.
        ref_id: The ``ref_id`` the POST carries, or ``None`` for a POST without one.

    Returns:
        What ``routine`` returns.

    Raises:
        RequestFailedError: ``routine``'s, unchanged but for the note and ``ref_id``.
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
            noted = outcome if ref_id is None else outcome_with_ref_id(outcome, ref_id)
            error.add_note(f"{noted[:1].upper()}{noted[1:]}.")
            if ref_id is not None:
                error.ref_id = ref_id
        raise


def post_noting_outcome(  # noqa: PLR0913 -- the request's parts a POST takes, plus the outcome
    state: ClientState,
    url: str,
    *,
    params: QueryParams | None = None,
    json: JSONValue | None = None,
    data: FormData | None = None,
    outcome: str,
    ref_id: str | None = None,
) -> Routine[Answer]:
    """Send one hooked POST; a failure Robinhood may have acted on carries ``outcome`` as a note.

    It runs through ``noting_outcome``, whose docstring says which failures get the note.

    Args:
        state: The client's state.
        url: The URL to POST to; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        outcome: What Robinhood may have done, a clause with no full stop.
        ref_id: The ``ref_id`` the body carries, as ``noting_outcome`` takes it.

    Returns:
        The judged answer.

    Raises:
        RequestFailedError: The request path's, as ``noting_outcome`` raises it.
        ValueError: Both ``json`` and ``data`` are given; nothing is sent.
    """
    return (
        yield from noting_outcome(
            exchange(state, "POST", url, params=params, json=json, data=data, hooked=True),
            url,
            outcome,
            ref_id=ref_id,
        )
    )


def post_with_ref_id(  # noqa: PLR0913 -- the POST's parts, its ref_id, outcome and reader
    state: ClientState,
    url: str,
    *,
    params: QueryParams | None = None,
    json: JSONValue | None = None,
    data: FormData | None = None,
    ref_id: str,
    outcome: str,
    reader: Callable[[Answer, str], _R],
) -> Routine[_R]:
    """Send an order's or a bank transfer's one POST, carrying ``ref_id``, and read its reply.

    The POST goes through ``post_noting_outcome`` with ``ref_id``. A success reply goes to
    ``reader`` with ``outcome_with_ref_id(outcome, ref_id)``, which the reader ends its
    ``UnexpectedResponseError`` messages with; any ``RequestFailedError`` it raises gets
    ``ref_id`` set too, so every error carrying the outcome carries the id.

    Args:
        state: The client's state.
        url: The URL to POST to; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON, holding ``ref_id``.
        data: A body sent as a form, holding ``ref_id``; not with ``json``.
        ref_id: The ``ref_id`` the body carries.
        outcome: What Robinhood may have done, a clause with no full stop.
        reader: Reads the judged answer as the record, given the id-bearing outcome.

    Returns:
        What ``reader`` returns.

    Raises:
        RequestFailedError: The POST's, as ``post_noting_outcome`` raises it, or the reader's,
            with ``ref_id`` set.
        ValueError: Both ``json`` and ``data`` are given; nothing is sent.
    """
    answer = yield from post_noting_outcome(
        state, url, params=params, json=json, data=data, outcome=outcome, ref_id=ref_id
    )
    try:
        return reader(answer, outcome_with_ref_id(outcome, ref_id))
    except RequestFailedError as error:
        error.ref_id = ref_id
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
    authorized: bool = True,
) -> Routine[JSONValue | None]:
    """Send a GET, POST, PATCH or DELETE and return the decoded JSON answer.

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
        authorized: Whether the request carries ``Authorization``; ``False`` sends none,
            neither the client's login nor a default header of its httpx2 client.

    Returns:
        The decoded answer; ``None`` for a POST, PATCH or DELETE answered with no body.

    Raises:
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        RequestRefusedError: The final status is outside 200 to 299, an unfollowed redirect
            included; ``body`` is the decoded JSON, else the text.
        UnexpectedResponseError: A body that isn't JSON, an empty body to a GET included, or
            a content encoding httpx2 can't decode.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        httpx2.InvalidURL: ``url`` with ``params`` can't be built into a URL; nothing is sent.
        ValueError: Both ``json`` and ``data`` are given, ``headers`` names ``Authorization``
            or ``User-Agent`` in any letter case, or ``authorized`` is False on a hooked
            request; nothing is sent.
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
        authorized=authorized,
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
