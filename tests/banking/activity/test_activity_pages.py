"""Every page or an exception, for each of the seven activity reads (AC-001-1c, 5, AC-002-4).

The records here declare none of a model's fields, so one synthetic record suits every
read; a ``marker`` in ``raw`` shows which page each model came from. Page two answers a
``next`` link with a query, so it is registered apart from page one.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, RequestRefusedError, UnexpectedResponseError
from greenrobin_stocks._models.base import Model
from tests.banking.activity.support import READS, assert_first_get, call, only_get, page
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit


def record(marker: str) -> dict[str, Any]:
    """A synthetic record of no declared field, tagged with ``marker``."""
    return {"marker": marker}


def next_link(url: str) -> str:
    """The synthetic link from page one to page two, on the read's own host."""
    return f"{url}?cursor=synthetic"


@pytest.fixture(params=READS, ids=[name for name, _, _ in READS])
def read(request: pytest.FixtureRequest) -> tuple[str, str, type[Model]]:
    """One of the seven reads: its method name, URL and model."""
    return request.param


def test_two_pages_are_returned_in_page_order_after_two_gets(
    client: Client, http: HttpMock, read: tuple[str, str, type[Model]]
):
    name, url, model = read
    http.get(url, json=page([record("1a"), record("1b")], next_link(url)))
    http.get(next_link(url), json=page([record("2a")]))

    results = call(client, name)

    assert [type(item) for item in results] == [model] * 3
    assert [item.raw["marker"] for item in results] == ["1a", "1b", "2a"]
    assert len(http.calls) == 2
    assert_first_get(http.calls[0], url)
    second = http.calls[1]
    assert second.request.method == "GET"
    assert str(second.request.url) == next_link(url)
    assert second.request.url.host == http.calls[0].request.url.host


def test_a_failed_second_page_raises_and_returns_no_list(
    client: Client, http: HttpMock, read: tuple[str, str, type[Model]]
):
    name, url, _ = read
    http.get(url, json=page([record("1a")], next_link(url)))
    http.get(next_link(url), json={"detail": "synthetic"}, status=500)

    with pytest.raises(RequestRefusedError) as caught:
        call(client, name)

    assert caught.value.status == 500
    assert caught.value.body == {"detail": "synthetic"}
    assert len(http.calls) == 2


def test_a_first_page_without_results_raises(
    client: Client, http: HttpMock, read: tuple[str, str, type[Model]]
):
    name, url, _ = read
    http.get(url, json={"next": None})

    with pytest.raises(UnexpectedResponseError) as caught:
        call(client, name)

    assert caught.value.status == 200
    only_get(http, url)


def test_an_empty_page_reads_as_an_empty_list(
    client: Client, http: HttpMock, read: tuple[str, str, type[Model]]
):
    name, url, _ = read
    http.get(url, json=page([]))

    assert call(client, name) == []
    only_get(http, url)


def test_an_empty_next_link_ends_the_read_after_one_get(
    client: Client, http: HttpMock, read: tuple[str, str, type[Model]]
):
    name, url, _ = read
    http.get(url, json=page([record("1a")], ""))

    results = call(client, name)

    assert [item.raw["marker"] for item in results] == ["1a"]
    only_get(http, url)


def test_nothing_is_remembered_between_two_calls(
    client: Client, http: HttpMock, read: tuple[str, str, type[Model]]
):
    name, url, _ = read
    http.get(url, json=page([record("first")]))
    http.get(url, json=page([record("second")]))

    first = call(client, name)
    second = call(client, name)

    assert [item.raw["marker"] for item in first] == ["first"]
    assert [item.raw["marker"] for item in second] == ["second"]
    assert len(http.calls) == 2
