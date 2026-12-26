"""Paginated reads: every page's items, or an exception; never a partial list.

A ``next`` link is followed only to an HTTPS host on ``robinhood.com``, and nothing is sent
to a link refused.
"""

import logging

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    RequestFailedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import JSONValue, paginate
from tests.conftest import HttpMock
from tests.harness import HarnessRun, run_routine
from tests.request.support import API, FAILURES, NUMMUS, assert_unchained, run_built
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

FIRST = f"{API}/positions/"
SECOND = f"{API}/positions/pages/2/?cursor=c2&page_size=2"
THIRD = f"{API}/positions/pages/3/?cursor=c3&page_size=2"
# The page URLs as a message names them: redacted, no query.
SECOND_REDACTED = f"{API}/positions/pages/{{id}}/"
LINK_PATH = "/hidden-path/?cursor=hidden-query"


def page(items: list[JSONValue], link: JSONValue) -> dict[str, JSONValue]:
    return {"results": items, "next": link}


def read(client: Client, url: str = FIRST, **params: str) -> list[JSONValue]:
    return run_routine(client, paginate(client._state, url, params=params or None))


def unexpected(client: Client) -> UnexpectedResponseError:
    with pytest.raises(UnexpectedResponseError) as raised:
        read(client)
    assert_unchained(raised.value)
    return raised.value


# Pages read in order, the params on the first request only


def test_three_pages_are_read_in_order_with_the_params_on_the_first_request(
    client: Client, http: HttpMock
):
    http.get(FIRST, query={"symbol": "AAPL"}, json=page([1, 2], SECOND))
    http.get(SECOND, json=page([3, 4], THIRD))
    http.get(THIRD, json=page([{"id": 5}], None))

    assert read(client, symbol="AAPL") == [1, 2, 3, 4, {"id": 5}]
    assert [str(call.request.url) for call in http.calls] == [f"{FIRST}?symbol=AAPL", SECOND, THIRD]


@pytest.mark.parametrize(
    "last", [{"next": None}, {}, {"next": ""}], ids=["null", "absent", "empty"]
)
def test_a_first_page_without_a_next_link_ends_the_read(
    client: Client, http: HttpMock, last: dict[str, JSONValue]
):
    http.get(FIRST, json={"results": ["a"], **last})

    assert read(client) == ["a"]
    assert len(http.calls) == 1


def test_a_single_empty_page_gives_an_empty_list(client: Client, http: HttpMock):
    http.get(FIRST, json=page([], None))

    assert read(client) == []


# A failed page raises its kind, naming that page, with no partial list


@pytest.mark.parametrize(("reply", "kind"), FAILURES)
def test_a_failed_first_page_raises_its_kind_naming_the_first_page(
    client: Client, http: HttpMock, reply: dict[str, object], kind: type[RequestFailedError]
):
    http.get(FIRST, **reply)

    with pytest.raises(kind) as raised:
        read(client)

    assert raised.value.url == FIRST
    assert f"GET {FIRST}" in str(raised.value)


@pytest.mark.parametrize(("reply", "kind"), FAILURES)
def test_a_failed_later_page_raises_its_kind_naming_that_page(
    client: Client, http: HttpMock, reply: dict[str, object], kind: type[RequestFailedError]
):
    http.get(FIRST, json=page([1, 2], SECOND))
    http.get(SECOND, **reply)

    with pytest.raises(kind) as raised:
        read(client)

    assert type(raised.value) is kind
    assert raised.value.url == SECOND_REDACTED
    assert f"GET {SECOND_REDACTED}" in str(raised.value)
    assert_unchained(raised.value)


# A page without a results list, or not an object, is an unexpected answer


@pytest.mark.parametrize(
    "body",
    [{"next": None}, {"results": {"a": 1}, "next": None}, {"results": None}, [1, 2]],
    ids=["no-results", "results-object", "results-null", "page-list"],
)
def test_a_page_without_a_results_list_raises_unexpected_with_its_status_and_body(
    client: Client, http: HttpMock, body: JSONValue
):
    http.get(FIRST, status=201, json=body)

    exc = unexpected(client)

    assert (exc.status, exc.body) == (201, body)
    assert (
        str(exc)
        == f"unexpected answer: GET {FIRST}, status 201: the page has no results list; {ANSWER_CLAUSE}"
    )


# A next link off Robinhood's HTTPS hosts is refused, and nothing sent to it


@pytest.mark.parametrize(
    ("link", "origin"),
    [
        ("http://api.robinhood.com", "http://api.robinhood.com"),
        ("https://example.com", "https://example.com"),
        ("https://robinhood.com.example.com", "https://robinhood.com.example.com"),
        ("https://evilrobinhood.com", "https://evilrobinhood.com"),
        ("https://api.robinhood.com@example.com", "https://example.com"),
        ("HTTPS://API.Robinhood.COM.example.com", "https://api.robinhood.com.example.com"),
        ("https://api.robinhood.com:8443", "https://api.robinhood.com:8443"),
    ],
)
def test_a_next_link_off_robinhood_is_refused_naming_its_scheme_and_host_only(
    client: Client, http: HttpMock, link: str, origin: str
):
    body = page([1], link + LINK_PATH)
    http.get(FIRST, json=body)

    exc = unexpected(client)

    assert (exc.status, exc.body) == (200, body)
    assert (
        str(exc)
        == f"unexpected answer: GET {FIRST}, status 200: the next link, to {origin}, isn't one the read follows; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    "link",
    [5, ["https://api.robinhood.com/x/"], {"href": "https://api.robinhood.com/x/"}, True],
    ids=["number", "list", "object", "bool"],
)
def test_a_next_link_that_isnt_a_string_is_refused(client: Client, http: HttpMock, link: JSONValue):
    body = page([1], link)
    http.get(FIRST, json=body)

    exc = unexpected(client)

    assert (exc.status, exc.body) == (200, body)
    assert (
        str(exc)
        == f"unexpected answer: GET {FIRST}, status 200: the next link isn't one the read follows; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    "link",
    ["http://[::1", "5", "/positions/?cursor=c2", "https:///no-host/"],
    ids=["unparsable", "digit", "relative", "hostless"],
)
def test_an_unparsable_schemeless_or_hostless_link_is_refused_without_an_origin(
    client: Client, http: HttpMock, link: str
):
    http.get(FIRST, json=page([1], link))

    exc = unexpected(client)

    assert (
        str(exc)
        == f"unexpected answer: GET {FIRST}, status 200: the next link isn't one the read follows; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 1


# A next link to a page already read is refused, so a read can't loop


def test_a_next_link_to_the_page_just_read_is_refused(client: Client, http: HttpMock):
    http.get(FIRST, json=page([1], SECOND))
    http.get(SECOND, json=page([2], SECOND))

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client)

    assert str(raised.value) == (
        f"unexpected answer: GET {SECOND_REDACTED}, status 200: the next link leads back to a page already read; {ANSWER_CLAUSE}"
    )
    assert raised.value.body == page([2], SECOND)
    assert_unchained(raised.value)
    assert len(http.calls) == 2


def test_a_next_link_back_to_an_earlier_page_is_refused(client: Client, http: HttpMock):
    http.get(FIRST, query={"symbol": "AAPL"}, json=page([1], SECOND))
    http.get(SECOND, json=page([2], f"{FIRST}?symbol=AAPL"))

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client, symbol="AAPL")

    assert str(raised.value).endswith(
        f"the next link leads back to a page already read; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 2


def test_a_next_link_back_with_its_query_reordered_is_refused(client: Client, http: HttpMock):
    http.get(FIRST, json=page([1], SECOND))
    http.get(SECOND, json=page([2], f"{API}/positions/pages/2/?page_size=2&cursor=c2"))

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client)

    assert str(raised.value).endswith(
        f"the next link leads back to a page already read; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 2


@pytest.mark.parametrize("fragment", ["#top", "#"])
def test_a_next_link_back_with_a_fragment_is_refused(client: Client, http: HttpMock, fragment: str):
    http.get(FIRST, json=page([1], SECOND))
    http.get(SECOND, json=page([2], f"{SECOND}{fragment}"))

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client)

    assert str(raised.value).endswith(
        f"the next link leads back to a page already read; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 2


def test_a_next_link_to_the_first_url_without_its_params_is_followed(
    client: Client, http: HttpMock
):
    http.get(FIRST, query={"symbol": "AAPL"}, json=page([1], FIRST))
    http.get(FIRST, query={}, json=page([2], None))

    assert read(client, symbol="AAPL") == [1, 2]


# Links on robinhood.com and its subdomains are followed


@pytest.mark.parametrize("host", ["https://robinhood.com", API, NUMMUS])
def test_a_next_link_on_robinhood_is_followed(client: Client, http: HttpMock, host: str):
    link = f"{host}/positions/?cursor=c2"
    http.get(FIRST, json=page([1], link))
    http.get(link, json=page([2], None))

    assert read(client) == [1, 2]
    assert str(http.calls[1].request.url) == link


def test_a_followed_link_the_redaction_rule_cant_split_is_logged_as_the_placeholder(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    # httpx2 accepts the full-width "#" in the userinfo, so the host rule follows the link,
    # but urlsplit refuses it.
    caplog.set_level(logging.DEBUG)
    link = "https://a\uff03b@api.robinhood.com/positions/?cursor=c2"
    http.get(FIRST, json=page([1], link))
    # Registered as sent: the mock splits its URLs with urlsplit too.
    http.get(str(httpx2.URL(link)), json=page([2], None))

    assert read(client) == [1, 2]
    assert len(http.calls) == 2
    sent = [r.args for r in caplog.records if r.name.startswith("greenrobin_stocks")]
    assert sent == [("GET", f"{API}/positions/", 200), ("GET", "<unparsable URL>", 200)]


# A caller-built client's default params never replace a link's own query


def test_a_caller_built_clients_default_params_keep_each_links_query(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(FIRST, query={"cursor": "x", "k": "v"}, json=page([1], SECOND))
    http.get(SECOND, query={"cursor": "c2", "k": "v", "page_size": "2"}, json=page([2], THIRD))
    http.get(THIRD, query={"cursor": "c3", "k": "v", "page_size": "2"}, json=page([3], None))

    def make(state: ClientState) -> Routine[list[JSONValue]]:
        return paginate(state, FIRST)

    items = run_built(harness_run.kind, make, own=False, params={"cursor": "x", "k": "v"})

    assert items == [1, 2, 3]
    assert len(http.calls) == 3
    assert http.calls[1].request.url.params["cursor"] == "c2"
    assert http.calls[2].request.url.params["cursor"] == "c3"
