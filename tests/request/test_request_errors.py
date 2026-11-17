"""The five request exceptions: hierarchy, constructor, message and redaction on construction."""

import inspect

import pytest

from greenrobin_stocks import (
    ConnectionFailedError,
    GreenrobinStocksError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from tests.request.support import ACCOUNT_URL, REDACTED_ACCOUNT_URL, REFUSAL, URL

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


# AC-001-8: the four kinds are siblings under the request-failure class, on the base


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


# The constructor (SD-6): keyword-only, method upper-cased, url redacted, args the message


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


@pytest.mark.parametrize("cls", list(PHRASES), ids=lambda k: k.__name__)
def test_each_class_documents_when_it_is_raised(cls: type[RequestFailedError]):
    assert (inspect.getdoc(cls) or "").strip()
    assert "Attributes:" in (inspect.getdoc(RequestFailedError) or "")
