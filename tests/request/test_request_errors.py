"""The request exceptions: hierarchy, constructor, message and redaction on construction."""

import copy
import inspect
import pickle
from collections.abc import Callable

import pytest

from greenrobin_stocks import (
    CancelAllError,
    ConnectionFailedError,
    GreenrobinStocksError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.settings import BACKOFF, BACKOFF_TEXT, MAX_RETRIES, MAX_RETRY_WAIT
from tests.request.support import (
    ACCOUNT_URL,
    QUERY_VALUE,
    REDACTED_ACCOUNT_URL,
    REFUSAL,
    URL,
    assert_no_secret,
)

pytestmark = pytest.mark.unit

KINDS: tuple[type[RequestFailedError], ...] = (
    RequestRefusedError,
    UnexpectedResponseError,
    RequestTimeoutError,
    ConnectionFailedError,
)
PHRASES = {
    RequestFailedError: "Request failed",
    RequestRefusedError: "Robinhood refused",
    UnexpectedResponseError: "Unexpected answer",
    RequestTimeoutError: "Timed out",
    ConnectionFailedError: "Connection failed",
}


# The kinds are siblings under the request-failure class, on the base


def test_the_request_failure_class_derives_from_the_library_base():
    assert issubclass(RequestFailedError, GreenrobinStocksError)


@pytest.mark.parametrize("kind", KINDS, ids=lambda k: k.__name__)
def test_each_kind_is_caught_by_the_request_failure_class_and_its_own_class_only(
    kind: type[RequestFailedError],
):
    exc = kind(method="GET", url=URL)

    with pytest.raises(RequestFailedError):
        raise exc
    with pytest.raises(kind):
        raise exc
    assert [other for other in KINDS if isinstance(exc, other)] == [kind]


# The constructor: keyword-only, method upper-cased, url redacted, args the message


@pytest.mark.parametrize("cls", list(PHRASES), ids=lambda k: k.__name__)
def test_the_constructor_takes_keywords_only(cls: type[RequestFailedError]):
    parameters = inspect.signature(cls).parameters

    assert list(parameters) == ["method", "url", "status", "body", "detail"]
    assert {p.kind for p in parameters.values()} == {inspect.Parameter.KEYWORD_ONLY}
    with pytest.raises(TypeError):
        cls("GET", URL)  # pyright: ignore[reportCallIssue]


@pytest.mark.parametrize("cls", list(PHRASES), ids=lambda k: k.__name__)
def test_the_message_names_kind_method_and_redacted_url(cls: type[RequestFailedError]):
    exc = cls(method="get", url=ACCOUNT_URL)

    assert (exc.method, exc.url, exc.status, exc.body) == ("GET", REDACTED_ACCOUNT_URL, None, None)
    assert str(exc) == f"{PHRASES[cls]}: GET {REDACTED_ACCOUNT_URL}"
    assert exc.args == (str(exc),)


def test_the_message_adds_the_status_then_the_detail():
    with_status = RequestRefusedError(method="post", url=URL, status=400, body=REFUSAL)
    with_both = UnexpectedResponseError(
        method="GET", url=URL, status=200, detail="body is not JSON"
    )
    with_detail = RequestTimeoutError(method="DELETE", url=URL, detail="ReadTimeout")

    assert str(with_status) == f"Robinhood refused: POST {URL}, status 400"
    assert str(with_both) == f"Unexpected answer: GET {URL}, status 200: body is not JSON"
    assert str(with_detail) == f"Timed out: DELETE {URL}: ReadTimeout"
    for exc in (with_status, with_both, with_detail):
        assert exc.args == (str(exc),)


def test_status_and_body_are_read_apart_from_the_message():
    exc = RequestRefusedError(method="POST", url=URL, status=400, body=REFUSAL)

    assert exc.status == 400
    assert exc.body == REFUSAL
    assert "buying power" not in str(exc)


def test_a_url_already_redacted_stays_the_same():
    exc = RequestFailedError(method="GET", url=REDACTED_ACCOUNT_URL)

    assert exc.url == REDACTED_ACCOUNT_URL


def test_the_url_loses_its_user_name_and_password():
    exc = RequestFailedError(method="GET", url=ACCOUNT_URL.replace("://", "://user:pw@"))

    assert exc.url == REDACTED_ACCOUNT_URL
    assert_no_secret(exc, "user", "pw")


# Every request exception's message and attributes survive pickle and copy, as a process
# pool needs; its __cause__, as any exception's, doesn't

COPIES: dict[str, Callable[[RequestFailedError], object]] = {
    "pickle": lambda exc: pickle.loads(pickle.dumps(exc)),  # noqa: S301 -- our own bytes
    "copy": copy.copy,
    "deepcopy": copy.deepcopy,
}


@pytest.mark.parametrize("copier", COPIES.values(), ids=list(COPIES))
@pytest.mark.parametrize(
    "exc",
    [
        *(
            cls(method="get", url=ACCOUNT_URL, status=400, body=REFUSAL, detail="d")
            for cls in PHRASES
        ),
        RetryLaterError(method="GET", url=URL, status=429, body=REFUSAL, retry_after=2.5),
        CancelAllError(
            cancelled_ids=["a"],
            failed_ids=["b"],
            first_failure=RequestRefusedError(method="POST", url=URL, status=400, body=REFUSAL),
        ),
        CancelAllError(
            cancelled_ids=["a"],
            failed_ids=[],
            first_failure=UnexpectedResponseError(method="GET", url=URL),
            uncancelled=2,
        ),
    ],
    ids=lambda exc: type(exc).__name__,
)
def test_the_exception_comes_back_whole(
    exc: RequestFailedError, copier: Callable[[RequestFailedError], object]
):
    copied = copier(exc)

    assert type(copied) is type(exc)
    assert isinstance(copied, RequestFailedError)
    assert copied.args == exc.args
    assert vars(copied) == vars(exc)


@pytest.mark.parametrize("cls", list(PHRASES), ids=lambda k: k.__name__)
def test_each_class_documents_when_it_is_raised(cls: type[RequestFailedError]):
    assert (inspect.getdoc(cls) or "").strip()
    assert "Attributes:" in (inspect.getdoc(RequestFailedError) or "")


# RetryLaterError is a refusal, carrying the wait, safe to log


def test_retry_later_is_caught_as_a_refusal_and_a_request_failure():
    exc = RetryLaterError(method="GET", url=URL, status=429, retry_after=1.0)

    for caught in (RetryLaterError, RequestRefusedError, RequestFailedError, GreenrobinStocksError):
        with pytest.raises(caught):
            raise exc
    assert [other for other in KINDS if isinstance(exc, other)] == [RequestRefusedError]


def test_retry_later_takes_keywords_only_with_no_wait_by_default():
    parameters = inspect.signature(RetryLaterError).parameters

    assert list(parameters) == ["method", "url", "status", "body", "detail", "retry_after"]
    assert {p.kind for p in parameters.values()} == {inspect.Parameter.KEYWORD_ONLY}
    assert parameters["retry_after"].default is None
    assert RetryLaterError(method="GET", url=URL).retry_after is None


@pytest.mark.parametrize(
    ("retry_after", "ending"),
    [(1.0, "retry after 1 s"), (2.5, "retry after 2.5 s"), (None, "no wait given")],
)
def test_retry_later_names_method_redacted_url_status_and_wait(
    retry_after: float | None, ending: str
):
    exc = RetryLaterError(
        method="get", url=ACCOUNT_URL, status=503, body=REFUSAL, retry_after=retry_after
    )

    assert str(exc) == f"Retry later: GET {REDACTED_ACCOUNT_URL}, status 503: {ending}"
    assert exc.args == (str(exc),)
    assert (exc.status, exc.body, exc.retry_after) == (503, REFUSAL, retry_after)
    assert_no_secret(exc, "buying power", QUERY_VALUE)


def test_retry_later_documents_the_retry_limits_from_the_constants():
    doc = " ".join((inspect.getdoc(RetryLaterError) or "").split())

    assert (
        f"at most ``max_retries`` times ({MAX_RETRIES} by default; ``0`` turns retrying off)"
        f" and {MAX_RETRY_WAIT:g} seconds of waiting"
    ) in doc
    assert f"it waits {BACKOFF_TEXT} seconds in turn" in doc
    assert f"then {BACKOFF[-1]:g} seconds before each later retry" in doc
    assert "retry_after:" in (inspect.getdoc(RetryLaterError) or "")
    assert "{" not in doc


# CancelAllError: a request failure built from the first failed cancel, holding both lists


def first_failure() -> RequestRefusedError:
    return RequestRefusedError(method="post", url=ACCOUNT_URL, status=400, body=REFUSAL)


def test_cancel_all_is_a_request_failure_of_no_single_kind():
    exc = CancelAllError(cancelled_ids=[], failed_ids=["b"], first_failure=first_failure())

    for caught in (CancelAllError, RequestFailedError, GreenrobinStocksError):
        with pytest.raises(caught):
            raise exc
    assert [kind for kind in KINDS if isinstance(exc, kind)] == []


def test_cancel_all_takes_keywords_only():
    parameters = inspect.signature(CancelAllError).parameters

    assert list(parameters) == ["cancelled_ids", "failed_ids", "first_failure", "uncancelled"]
    assert parameters["uncancelled"].default == 0
    assert {p.kind for p in parameters.values()} == {inspect.Parameter.KEYWORD_ONLY}


def test_cancel_all_holds_the_ids_and_the_first_failures_request_chained_as_cause():
    cause = first_failure()
    exc = CancelAllError(cancelled_ids=["a", "c"], failed_ids=["b"], first_failure=cause)

    assert (exc.cancelled_ids, exc.failed_ids) == (("a", "c"), ("b",))
    assert (exc.method, exc.url, exc.status, exc.body) == (
        "POST",
        REDACTED_ACCOUNT_URL,
        400,
        REFUSAL,
    )
    assert exc.__cause__ is cause
    assert exc.__suppress_context__


def test_cancel_all_message_counts_the_failures_and_names_no_id_or_body():
    exc = CancelAllError(
        cancelled_ids=["id-cancelled"], failed_ids=["id-failed"], first_failure=first_failure()
    )

    assert str(exc) == (
        f"Cancel-all failed: POST {REDACTED_ACCOUNT_URL}, status 400: "
        "1 of 2 cancels failed, the first with RequestRefusedError"
    )
    assert exc.args == (str(exc),)
    assert_no_secret(exc, "id-cancelled", "id-failed", "buying power", QUERY_VALUE)


def test_cancel_all_counts_the_open_orders_it_could_not_cancel_naming_no_id():
    exc = CancelAllError(
        cancelled_ids=["id-cancelled"],
        failed_ids=["id-failed"],
        first_failure=first_failure(),
        uncancelled=3,
    )

    assert exc.uncancelled == 3
    assert str(exc) == (
        f"Cancel-all failed: POST {REDACTED_ACCOUNT_URL}, status 400: "
        "1 of 2 cancels failed, the first with RequestRefusedError; "
        "3 open orders with an id or record that can't be read weren't cancelled: "
        "cancel them in the Robinhood app"
    )
    assert_no_secret(exc, "id-cancelled", "id-failed")


def test_cancel_all_with_only_uncancelled_orders_gives_their_count_alone():
    exc = CancelAllError(
        cancelled_ids=["id-cancelled"],
        failed_ids=[],
        first_failure=UnexpectedResponseError(method="GET", url=URL),
        uncancelled=1,
    )

    assert str(exc).endswith(
        ": 1 open order with an id or record that can't be read wasn't cancelled: "
        "cancel it in the Robinhood app"
    )
    assert "cancels failed" not in str(exc)


def test_cancel_all_with_nothing_failed_or_uncancelled_ends_its_message_at_the_url():
    exc = CancelAllError(
        cancelled_ids=["id-cancelled"],
        failed_ids=[],
        first_failure=UnexpectedResponseError(method="GET", url=URL),
    )

    assert str(exc) == f"Cancel-all failed: GET {URL}"


def test_cancel_all_counts_none_uncancelled_by_default():
    exc = CancelAllError(cancelled_ids=[], failed_ids=["b"], first_failure=first_failure())

    assert exc.uncancelled == 0
    assert "Robinhood app" not in str(exc)
