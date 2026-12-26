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
from tests.request.support import (
    ACCOUNT_NUMBER,
    ACCOUNT_URL,
    HTML,
    QUERY_VALUE,
    REDACTED_ACCOUNT_URL,
    REFUSAL,
    SAID,
    URL,
    assert_no_secret,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

REASON = REFUSAL["detail"]

KINDS: tuple[type[RequestFailedError], ...] = (
    RequestRefusedError,
    UnexpectedResponseError,
    RequestTimeoutError,
    ConnectionFailedError,
)
PHRASES = {
    RequestFailedError: "request failed",
    RequestRefusedError: "Robinhood refused",
    UnexpectedResponseError: "unexpected answer",
    RequestTimeoutError: "timed out",
    ConnectionFailedError: "connection failed",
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
    ending = f"; {ANSWER_CLAUSE}" if cls is UnexpectedResponseError else ""
    assert str(exc) == f"{PHRASES[cls]}: GET {REDACTED_ACCOUNT_URL}{ending}"
    assert exc.args == (str(exc),)


def test_the_message_adds_the_status_then_the_detail():
    with_status = RequestRefusedError(method="post", url=URL, status=400, body=REFUSAL)
    with_both = UnexpectedResponseError(
        method="GET", url=URL, status=200, detail="the body isn't JSON"
    )
    with_detail = RequestTimeoutError(method="DELETE", url=URL, detail="ReadTimeout")

    assert str(with_status) == f"Robinhood refused: POST {URL}, status 400{SAID}"
    assert str(with_both) == (
        f"unexpected answer: GET {URL}, status 200: the body isn't JSON; {ANSWER_CLAUSE}"
    )
    assert str(with_detail) == f"timed out: DELETE {URL}: ReadTimeout"
    for exc in (with_status, with_both, with_detail):
        assert exc.args == (str(exc),)


def test_status_and_body_are_read_apart_from_the_message():
    body = {**REFUSAL, "account": ACCOUNT_NUMBER, "code": "synthetic-code"}
    exc = RequestRefusedError(method="POST", url=URL, status=400, body=body)

    assert exc.status == 400
    assert exc.body == body
    assert_no_secret(exc, "synthetic-code", "account")


# A refusal quotes Robinhood's own short reason, from its detail text, and nothing else of
# the body


def refused(body: object) -> str:
    return str(RequestRefusedError(method="POST", url=URL, status=400, body=body))


def test_a_refusal_quotes_the_detail_text_of_its_body():
    assert refused(REFUSAL) == f"Robinhood refused: POST {URL}, status 400, saying {REASON!r}"


def test_a_refusal_quotes_the_first_detail_of_an_errors_list():
    body = {
        "type": "validation_error",
        "errors": [{"attr": "symbol", "detail": REASON}, {"attr": None, "detail": "second"}],
    }

    assert refused(body) == f"Robinhood refused: POST {URL}, status 400, saying {REASON!r}"


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(None, id="no-body"),
        pytest.param("", id="empty"),
        pytest.param(HTML, id="not-json"),
        pytest.param(REASON, id="json-string"),
        pytest.param([REFUSAL], id="json-list"),
        pytest.param({"message": REASON}, id="no-detail"),
        pytest.param({"detail": ["Not enough", "buying power."]}, id="detail-list"),
        pytest.param({"detail": 5}, id="detail-number"),
        pytest.param({"detail": None}, id="detail-null"),
        pytest.param({"detail": {"text": REASON}}, id="detail-object"),
        pytest.param({"detail": " \n\t "}, id="detail-blank"),
        pytest.param({"errors": []}, id="errors-empty"),
        pytest.param({"errors": [REASON]}, id="errors-of-strings"),
        pytest.param({"errors": [{"detail": 5}]}, id="errors-detail-number"),
        pytest.param({"errors": {"detail": REASON}}, id="errors-object"),
    ],
)
def test_a_refusal_with_no_detail_text_quotes_nothing(body: object):
    assert refused(body) == f"Robinhood refused: POST {URL}, status 400"


def test_a_detail_text_takes_precedence_over_an_errors_list():
    body = {"detail": REASON, "errors": [{"detail": "second"}]}

    assert refused(body).endswith(f", saying {REASON!r}")


def test_a_reason_over_the_limit_is_cut_and_says_so():
    words = "word " * 40
    cut = words[:119]

    assert refused({"detail": words}) == (
        f"Robinhood refused: POST {URL}, status 400, saying "
        f"{cut + '…'!r} (cut short; body holds the whole text)"
    )


def test_a_reason_at_the_limit_is_quoted_whole():
    words = "x" * 120

    assert refused({"detail": words}).endswith(f", saying {words!r}")


def test_a_reason_keeps_the_message_on_one_line_with_control_characters_escaped():
    message = refused({"detail": "Not enough\r\n  buying\tpower.\x1b\x07\u202e\x00"})

    assert message == (
        f"Robinhood refused: POST {URL}, status 400, saying "
        "'Not enough buying power.\\x1b\\x07\\u202e\\x00'"
    )
    assert message.isprintable()


@pytest.mark.parametrize(
    ("detail", "quoted"),
    [
        pytest.param(
            f"Account {ACCOUNT_NUMBER} is closed.", "Account {id} is closed.", id="account"
        ),
        pytest.param("Token acc-Tk7Qw2 expired.", "Token acc-{id} expired.", id="token"),
        pytest.param("Account 123456789 is closed.", "Account {id} is closed.", id="digits"),
        pytest.param("Account 123456 is closed.", "Account {id} is closed.", id="six-digits"),
        pytest.param("Buy 12345 shares.", "Buy 12345 shares.", id="five-digits-kept"),
        pytest.param(
            "Account 1234-5678-9012 is closed.", "Account {id} is closed.", id="dashed-groups"
        ),
        pytest.param("Call 555 123 4567 now.", "Call {id} now.", id="spaced-groups"),
        pytest.param("Lots 12 34 5 left.", "Lots 12 34 5 left.", id="five-grouped-digits-kept"),
        pytest.param(
            "Write to jane.doe@example.com.", "Write to {id}", id="email-with-its-punctuation"
        ),
        pytest.param("Ref 123 456@example.com.", "Ref 123 {id}", id="email-after-digits"),
        pytest.param(
            "Key abcdefghijklmnopqrstuvwxyzABCDEFGH refused for Jane.",
            "Key abcdefghijklmnopqrstuvwxyzABCDEFGH refused for Jane.",
            id="letters-only-kept",
        ),
        pytest.param(
            "You can sell 10 shares of AAPL at $1,000.50 by 12345.",
            "You can sell 10 shares of AAPL at $1,000.50 by 12345.",
            id="numbers-kept",
        ),
        pytest.param("Total 1,234,567 shares.", "Total 1,234,567 shares.", id="comma-groups-kept"),
        pytest.param("Ref 1234.5678.9012.", "Ref 1234.5678.9012.", id="dot-groups-kept"),
        pytest.param("Ref 1234/5678/9012.", "Ref 1234/5678/9012.", id="slash-groups-kept"),
        pytest.param("Ref 12_345_678.", "Ref 12_345_678.", id="underscore-groups-kept"),
        pytest.param("Ref 12_3456789.", "Ref 12_{id}.", id="six-digit-group-masked"),
        pytest.param(
            "Account 5QR-12345 closed.",
            "Account {id}-12345 closed.",
            id="short-group-beside-a-masked-word-kept",
        ),
    ],
)
def test_a_reason_shows_each_word_that_may_be_a_secret_as_an_id(detail: str, quoted: str):
    assert refused({"detail": detail}).endswith(f", saying {quoted!r}")


def test_a_reason_is_masked_before_it_is_cut():
    detail = "x" * 115 + " " + ACCOUNT_NUMBER

    message = refused({"detail": detail})

    assert ACCOUNT_NUMBER not in message
    assert message.endswith(f"{'x' * 115 + ' {id}'!r}")


@pytest.mark.parametrize("start", [117, 118, 119, 120])
def test_a_cut_leaves_out_a_placeholder_it_would_split_and_the_space_before_it(start: int):
    words = "x" * (start - 1) + " " + ACCOUNT_NUMBER + " and more"

    assert refused({"detail": words}).endswith(
        f", saying {'x' * (start - 1) + '…'!r} (cut short; body holds the whole text)"
    )


def test_a_cut_keeps_a_placeholder_that_fits_whole():
    words = "x" * 115 + " " + ACCOUNT_NUMBER + " and more"

    assert refused({"detail": words}).endswith(
        f", saying {'x' * 115 + ' {id}…'!r} (cut short; body holds the whole text)"
    )


def test_a_reason_comes_before_a_refusals_own_detail():
    exc = RetryLaterError(method="GET", url=URL, status=429, body=REFUSAL, retry_after=2.0)

    assert str(exc) == f"retry later: GET {URL}, status 429, saying {REASON!r}: retry after 2 s"


@pytest.mark.parametrize("cls", [UnexpectedResponseError, RequestTimeoutError, CancelAllError])
def test_only_a_refusal_quotes_the_reason(cls: type[RequestFailedError]):
    if cls is CancelAllError:
        exc: RequestFailedError = CancelAllError(
            cancelled_ids=[], failed_ids=["b"], first_failure=first_failure()
        )
    else:
        exc = cls(method="GET", url=URL, status=200, body=REFUSAL)

    assert "buying power" not in str(exc)


def test_a_detail_that_holds_the_report_clause_keeps_it_once():
    detail = f"the reply can't be read as an order (why); {ANSWER_CLAUSE}; the order may be placed"

    exc = UnexpectedResponseError(method="POST", url=URL, status=201, detail=detail)

    assert str(exc) == f"unexpected answer: POST {URL}, status 201: {detail}"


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
    [
        (1.0, "retry after 1 s"),
        (2.5, "retry after 2.5 s"),
        (None, "Robinhood didn't say how long to wait"),
    ],
)
def test_retry_later_names_method_redacted_url_status_and_wait(
    retry_after: float | None, ending: str
):
    exc = RetryLaterError(
        method="get", url=ACCOUNT_URL, status=503, body=REFUSAL, retry_after=retry_after
    )

    assert str(exc) == f"retry later: GET {REDACTED_ACCOUNT_URL}, status 503{SAID}: {ending}"
    assert exc.args == (str(exc),)
    assert (exc.status, exc.body, exc.retry_after) == (503, REFUSAL, retry_after)
    assert_no_secret(exc, QUERY_VALUE)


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
        f"cancel-all failed: POST {REDACTED_ACCOUNT_URL}, status 400: "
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
        f"cancel-all failed: POST {REDACTED_ACCOUNT_URL}, status 400: "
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

    assert str(exc) == f"cancel-all failed: GET {URL}"


def test_cancel_all_counts_none_uncancelled_by_default():
    exc = CancelAllError(cancelled_ids=[], failed_ids=["b"], first_failure=first_failure())

    assert exc.uncancelled == 0
    assert "Robinhood app" not in str(exc)
