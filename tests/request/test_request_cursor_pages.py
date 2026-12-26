"""Paginated reads in cursor mode: each page's ``next`` sent back as a query parameter.

Every later page is requested at the first page's URL, with the first page's params and
the cursor; no link is followed. A ``next`` that is not a non-empty string, or that would
ask again for a page already read, is refused before anything more is sent.
"""

import pytest

from greenrobin_stocks import Client, RequestFailedError, UnexpectedResponseError
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import JSONValue, paginate
from tests.conftest import HttpMock
from tests.harness import HarnessRun, run_routine
from tests.request.support import (
    API,
    CALLER_BUILT,
    FAILURES,
    HARNESS,
    OWN,
    assert_unchained,
    run,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

ORDERS = f"{API}/synthetic-cursor-orders/"
FILTER = {"contractType": "OUTRIGHT"}
PROTECTED = {"Rh-Contract-Protected": "true"}
CURSOR_VALUE = "synthetic-cursor-token"


def page(items: list[JSONValue], cursor: JSONValue) -> dict[str, JSONValue]:
    return {"results": items, "next": cursor}


def read(client: Client, *, headers: dict[str, str] | None = None) -> list[JSONValue]:
    return run_routine(
        client,
        paginate(client._state, ORDERS, params=FILTER, headers=headers, cursor_param="cursor"),
    )


def queries(http: HttpMock) -> list[dict[str, str]]:
    """Each request's query, after checking every request went to the first page's URL."""
    for call in http.calls:
        assert str(call.request.url.copy_with(query=None)) == ORDERS
    return [dict(call.request.url.params) for call in http.calls]


# Every page's results, in order; each later page at the first URL with the first params


@pytest.mark.parametrize("pages", [2, 3])
def test_a_cursor_read_returns_every_pages_results_in_order(
    client: Client, http: HttpMock, pages: int
):
    cursors = [f"c{n}" for n in range(2, pages + 1)]
    http.get(ORDERS, query=FILTER, json=page([1], cursors[0]))
    for n, cursor in enumerate(cursors, start=2):
        following = cursors[n - 1] if n - 1 < len(cursors) else None
        http.get(ORDERS, query={**FILTER, "cursor": cursor}, json=page([n], following))

    assert read(client) == list(range(1, pages + 1))
    assert queries(http) == [FILTER, *({**FILTER, "cursor": cursor} for cursor in cursors)]


def test_the_per_request_headers_are_on_every_page(client: Client, http: HttpMock):
    http.get(ORDERS, query=FILTER, json=page([1], "c2"))
    http.get(ORDERS, query={**FILTER, "cursor": "c2"}, json=page([2], "c3"))
    http.get(ORDERS, query={**FILTER, "cursor": "c3"}, json=page([3], None))

    assert read(client, headers=PROTECTED) == [1, 2, 3]
    assert len(http.calls) == 3
    for call in http.calls:
        assert call.request.headers.get_list("Rh-Contract-Protected") == ["true"]


def test_a_next_that_is_a_robinhood_link_is_sent_as_the_cursor_not_followed(
    client: Client, http: HttpMock
):
    link = f"{API}/elsewhere/?cursor=c2"
    http.get(ORDERS, query=FILTER, json=page([1], link))
    http.get(ORDERS, query={**FILTER, "cursor": link}, json=page([2], None))

    assert read(client) == [1, 2]
    assert queries(http) == [FILTER, {**FILTER, "cursor": link}]


@pytest.mark.parametrize("build", [HARNESS, OWN, CALLER_BUILT])
def test_a_cursor_read_is_the_same_on_each_way_a_client_is_built(
    harness_run: HarnessRun, client: Client, http: HttpMock, build: str
):
    http.get(ORDERS, query=FILTER, json=page([1], "c2"))
    http.get(ORDERS, query={**FILTER, "cursor": "c2"}, json=page([2], None))

    def make(state: ClientState) -> Routine[list[JSONValue]]:
        return paginate(state, ORDERS, params=FILTER, headers=PROTECTED, cursor_param="cursor")

    assert run(build, client, harness_run.kind, make) == [1, 2]
    assert queries(http) == [FILTER, {**FILTER, "cursor": "c2"}]
    for call in http.calls:
        assert call.request.headers.get_list("Rh-Contract-Protected") == ["true"]


# A null or absent next ends the read, on the first page or a later one


ENDS = [{"next": None}, {}]
END_IDS = ["null", "absent"]


@pytest.mark.parametrize("last", ENDS, ids=END_IDS)
def test_a_first_page_without_a_cursor_ends_the_read(
    client: Client, http: HttpMock, last: dict[str, JSONValue]
):
    http.get(ORDERS, query=FILTER, json={"results": ["a"], **last})

    assert read(client) == ["a"]
    assert len(http.calls) == 1


@pytest.mark.parametrize("last", ENDS, ids=END_IDS)
def test_a_later_page_without_a_cursor_ends_the_read(
    client: Client, http: HttpMock, last: dict[str, JSONValue]
):
    http.get(ORDERS, query=FILTER, json=page(["a"], "c2"))
    http.get(ORDERS, query={**FILTER, "cursor": "c2"}, json={"results": ["b"], **last})

    assert read(client) == ["a", "b"]
    assert len(http.calls) == 2


# A next that isn't a non-empty string is refused, and nothing more is sent


REFUSED = [
    pytest.param("", id="empty"),
    pytest.param(5, id="number"),
    pytest.param(True, id="bool"),
    pytest.param([CURSOR_VALUE], id="list"),
    pytest.param({"cursor": CURSOR_VALUE}, id="object"),
]


@pytest.mark.parametrize("cursor", REFUSED)
def test_a_first_page_cursor_that_isnt_a_non_empty_string_is_refused(
    client: Client, http: HttpMock, cursor: JSONValue
):
    body = page([1], cursor)
    http.get(ORDERS, query=FILTER, json=body)
    # Answers any further request, so only the refusal keeps it unsent.
    http.get(ORDERS, json=page([2], None))

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client)

    assert_unchained(raised.value)
    assert (raised.value.status, raised.value.body) == (200, body)
    assert (
        str(raised.value)
        == f"unexpected answer: GET {ORDERS}, status 200: the next cursor isn't a non-empty string; {ANSWER_CLAUSE}"
    )
    assert CURSOR_VALUE not in str(raised.value)
    assert len(http.calls) == 1


@pytest.mark.parametrize("cursor", REFUSED)
def test_a_later_page_cursor_that_isnt_a_non_empty_string_is_refused(
    client: Client, http: HttpMock, cursor: JSONValue
):
    http.get(ORDERS, query=FILTER, json=page([1], "c2"))
    http.get(ORDERS, query={**FILTER, "cursor": "c2"}, json=page([2], cursor))
    http.get(ORDERS, json=page([3], None))

    with pytest.raises(UnexpectedResponseError, match="the next cursor isn't a non-empty string"):
        read(client)

    assert len(http.calls) == 2


def test_a_next_cursor_repeating_the_one_sent_is_refused(client: Client, http: HttpMock):
    http.get(ORDERS, query=FILTER, json=page([1], CURSOR_VALUE))
    body = page([2], CURSOR_VALUE)
    http.get(ORDERS, query={**FILTER, "cursor": CURSOR_VALUE}, json=body)

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client)

    assert (raised.value.status, raised.value.body) == (200, body)
    assert str(raised.value) == (
        f"unexpected answer: GET {ORDERS}, status 200: the next cursor leads back to a page already read; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 2


def test_a_next_cursor_back_to_an_earlier_page_is_refused(client: Client, http: HttpMock):
    http.get(ORDERS, query=FILTER, json=page([1], "c2"))
    http.get(ORDERS, query={**FILTER, "cursor": "c2"}, json=page([2], "c3"))
    body = page([3], "c2")
    http.get(ORDERS, query={**FILTER, "cursor": "c3"}, json=body)

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client)

    assert_unchained(raised.value)
    assert (raised.value.status, raised.value.body) == (200, body)
    assert str(raised.value) == (
        f"unexpected answer: GET {ORDERS}, status 200: the next cursor leads back to a page already read; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 3


# A later page that fails, or has no results list, raises as in link mode


@pytest.mark.parametrize(("reply", "kind"), FAILURES)
def test_a_failed_later_page_raises_its_kind_naming_the_read_url(
    client: Client, http: HttpMock, reply: dict[str, object], kind: type[RequestFailedError]
):
    http.get(ORDERS, query=FILTER, json=page([1], CURSOR_VALUE))
    http.get(ORDERS, query={**FILTER, "cursor": CURSOR_VALUE}, **reply)

    with pytest.raises(kind) as raised:
        read(client)

    assert type(raised.value) is kind
    assert raised.value.url == ORDERS
    assert f"GET {ORDERS}" in str(raised.value)
    assert CURSOR_VALUE not in str(raised.value)
    assert_unchained(raised.value)


def test_a_later_page_without_a_results_list_raises_unexpected(client: Client, http: HttpMock):
    http.get(ORDERS, query=FILTER, json=page([1], "c2"))
    http.get(ORDERS, query={**FILTER, "cursor": "c2"}, json={"next": None})

    with pytest.raises(UnexpectedResponseError) as raised:
        read(client)

    assert (
        str(raised.value)
        == f"unexpected answer: GET {ORDERS}, status 200: the page has no results list; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 2
