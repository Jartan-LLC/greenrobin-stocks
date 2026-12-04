"""All watchlists: models, every page, failures raising, the login guard."""

import datetime
import logging
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    LoginRequiredError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
    Watchlist,
)
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.declared_keys import assert_kept_in_raw
from tests.documents.watchlists.support import (
    LIST_1,
    LIST_2,
    LIST_3,
    LISTS_URL,
    lists_link,
    load,
    page,
    register_lists,
    sent,
    watchlist,
)

pytestmark = pytest.mark.unit

UTC = datetime.UTC


# The committed reply reads as three Watchlists, from one GET


def test_the_committed_reply_reads_as_watchlists(client: Client, http: HttpMock):
    reply = load("get_all_watchlists")
    http.get(LISTS_URL, query={}, json=reply)
    entries = reply["results"]

    result = client.get_all_watchlists()

    assert sent(http) == [f"GET {LISTS_URL}"]
    assert isinstance(result, list)
    assert len(result) == len(entries) == 3
    assert all(type(w) is Watchlist for w in result)
    assert [w.raw for w in result] == entries
    assert [w.id for w in result] == [entry["id"] for entry in entries]
    assert [w.display_name for w in result] == [entry["display_name"] for entry in entries]
    first = result[0]
    assert type(first.id) is str
    assert type(first.display_name) is str
    assert type(first.item_count) is int
    assert first.item_count == entries[0]["item_count"]
    assert first.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert first.updated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def test_fields_the_model_does_not_declare_stay_in_raw(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, icon_emoji="*", followed=True)])

    (only,) = client.get_all_watchlists()

    assert only.raw["icon_emoji"] == "*"
    assert only.raw["followed"] is True
    assert not hasattr(only, "icon_emoji")


def test_a_present_description_stays_in_raw_as_sent(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, display_description="Synthetic notes")])

    (only,) = client.get_all_watchlists()

    assert only.raw["display_description"] == "Synthetic notes"
    assert not hasattr(only, "display_description")


# No lists read []


def test_no_lists_read_an_empty_list(client: Client, http: HttpMock):
    http.get(LISTS_URL, query={}, json={"results": []})

    assert client.get_all_watchlists() == []
    assert sent(http) == [f"GET {LISTS_URL}"]


# Every page, in page order; a failed page raises


def test_every_page_is_read_in_order(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "A"), watchlist(LIST_2, "B")], [watchlist(LIST_3, "C")])

    result = client.get_all_watchlists()

    assert [w.id for w in result] == [LIST_1, LIST_2, LIST_3]
    assert sent(http) == [f"GET {LISTS_URL}", f"GET {lists_link(2)}"]


def test_a_reply_without_a_next_key_is_one_page(client: Client, http: HttpMock):
    reply = load("get_all_watchlists")
    assert "next" not in reply
    http.get(LISTS_URL, query={}, json=reply)

    client.get_all_watchlists()

    assert len(http.calls) == 1


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        pytest.param({"status": 500, "body": "synthetic"}, RequestRefusedError, id="refused"),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
    ],
)
def test_a_failed_second_page_raises(
    client: Client, http: HttpMock, reply: dict[str, Any], expected: type[Exception]
):
    http.get(LISTS_URL, query={}, json=page([watchlist(LIST_1)], lists_link(2)))
    http.get(LISTS_URL, query={"cursor": "2"}, **reply)

    with pytest.raises(expected) as excinfo:
        client.get_all_watchlists()

    assert type(excinfo.value) is expected
    assert len(http.calls) == 2


# The request path's exception reaches the caller


@pytest.mark.parametrize("status", [403, 404, 500])
def test_a_failure_status_raises_with_status_and_body(client: Client, http: HttpMock, status: int):
    http.get(LISTS_URL, query={}, status=status, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as excinfo:
        client.get_all_watchlists()

    assert excinfo.value.status == status
    assert excinfo.value.body == {"detail": "synthetic"}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param(httpx2.ReadTimeout("synthetic timeout"), RequestTimeoutError, id="timeout"),
        pytest.param(httpx2.ConnectError("synthetic"), ConnectionFailedError, id="connect"),
        pytest.param("not json", UnexpectedResponseError, id="not-json"),
    ],
)
def test_a_failed_request_raises_its_kind(
    client: Client, http: HttpMock, body: object, expected: type[RequestFailedError]
):
    http.get(LISTS_URL, query={}, body=body)

    with pytest.raises(expected) as excinfo:
        client.get_all_watchlists()

    assert type(excinfo.value) is expected


def test_an_unreadable_list_raises_naming_the_field(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1), watchlist(LIST_2, item_count="several")])

    with pytest.raises(UnreadableFieldError, match=r"^Watchlist\.item_count: "):
        client.get_all_watchlists()


# A client not logged in sends nothing


def test_a_client_not_logged_in_raises_and_sends_nothing(logged_out_client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1)])

    with pytest.raises(LoginRequiredError):
        logged_out_client.get_all_watchlists()

    assert http.calls == []


# The area logs nothing of its own


def test_the_area_logs_nothing_of_its_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    register_lists(http, [watchlist(LIST_1)])
    http.get(LISTS_URL, query={}, status=500, body="synthetic")

    with caplog.at_level(logging.DEBUG):
        client.get_all_watchlists()
        with pytest.raises(RequestRefusedError):
            client.get_all_watchlists()

    names = {record.name for record in caplog.records}
    assert any(name.startswith("greenrobin_stocks._request") for name in names)
    assert not any(name.startswith("greenrobin_stocks._documents") for name in names)


def test_a_lists_description_stays_in_raw_named_in_the_docstring():
    sent = {"display_description": None}

    assert_kept_in_raw(Watchlist, build(Watchlist, sent), sent)
