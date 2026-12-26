"""One watchlist's items by name: the name resolution, the items as models, refusals."""

import datetime
import re
from decimal import Decimal
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AmbiguousWatchlistError,
    Client,
    GreenrobinStocksError,
    IncompleteResponseError,
    LoginRequiredError,
    RequestRefusedError,
    UnknownWatchlistError,
    UnreadableFieldError,
    WatchlistItem,
)
from greenrobin_stocks._documents._watchlists.lists import resolve_list_id
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.declared_keys import assert_kept_in_raw
from tests.documents.watchlists.support import (
    ITEM_1,
    ITEM_2,
    ITEM_3,
    ITEMS_URL,
    LIST_1,
    LIST_2,
    LISTS_URL,
    item,
    items_link,
    load,
    register_items,
    register_lists,
    sent,
    watchlist,
)
from tests.harness import run_routine
from tests.support import ANSWER_CLAUSE, REMOVED

pytestmark = pytest.mark.unit

UTC = datetime.UTC

TEXT_FIELDS = ["id", "list_id", "object_id", "object_type", "symbol", "name", "state"]
NUMBER_FIELDS = [
    "weight",
    "price",
    "bid_price",
    "ask_price",
    "previous_close",
    "high",
    "low",
    "high_52_weeks",
    "low_52_weeks",
    "market_cap",
    "pe_ratio",
    "average_volume",
    "one_day_dollar_change",
    "one_day_percent_change",
    "one_day_rolling_dollar_change",
    "one_day_rolling_percent_change",
    "volume",
]
COUNT_FIELDS = ["open_positions"]


def items_request(list_id: str) -> str:
    return f"GET {ITEMS_URL}?list_id={list_id}"


# The committed replies read as the named list's items


def test_the_committed_items_read_as_models(client: Client, http: HttpMock):
    lists = load("get_all_watchlists")
    reply = load("get_watchlist_by_name", 2)
    entries = reply["results"]
    (list_id,) = {entry["list_id"] for entry in entries}
    (name,) = [w["display_name"] for w in lists["results"] if w["id"] == list_id]
    http.get(LISTS_URL, query={}, json=lists)
    http.get(ITEMS_URL, query={"list_id": list_id}, json=reply)

    result = client.get_watchlist_by_name(name)

    assert sent(http) == [f"GET {LISTS_URL}", items_request(list_id)]
    assert isinstance(result, list)
    assert len(result) == len(entries) == 16
    assert all(type(i) is WatchlistItem for i in result)
    assert [i.raw for i in result] == entries
    for model in result:
        for field in TEXT_FIELDS:
            assert type(getattr(model, field)) is str, field
        assert model.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
        assert model.updated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
        for field in NUMBER_FIELDS:
            value, raw = getattr(model, field), model.raw.get(field)
            assert (value is None) if raw is None else (type(value) is Decimal), field
        for field in COUNT_FIELDS:
            assert type(getattr(model, field)) is int, field
        assert type(model.holdings) is bool
        assert not hasattr(model, "open_price")
    first = result[0]
    assert first.weight == Decimal("1.55555")
    assert first.price == Decimal("1.0")
    assert type(first.volume) is Decimal
    assert first.volume == 1
    assert first.open_positions == 1
    assert first.holdings is False
    assert first.object_type == "instrument"


# A fractional volume reads with every digit, so an item that isn't a stock can't fail the list


def test_a_fractional_volume_reads_as_its_decimal(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1, volume="123.45")])

    (only,) = client.get_watchlist_by_name("Tech")

    assert type(only.volume) is Decimal
    assert only.volume == Decimal("123.45")


def test_a_list_mixing_a_fractional_pair_with_the_committed_stocks_reads_whole(
    client: Client, http: HttpMock
):
    lists = load("get_all_watchlists")
    stocks = load("get_watchlist_by_name", 2)["results"]
    (list_id,) = {entry["list_id"] for entry in stocks}
    (name,) = [w["display_name"] for w in lists["results"] if w["id"] == list_id]
    pair = item(ITEM_3, list_id, object_type="currency_pair", symbol="BTC-USD", volume=0.12345678)
    http.get(LISTS_URL, query={}, json=lists)
    http.get(ITEMS_URL, query={"list_id": list_id}, json={"next": None, "results": [*stocks, pair]})

    result = client.get_watchlist_by_name(name)

    assert [i.raw for i in result] == [*stocks, pair]
    *read_stocks, read_pair = result
    assert read_pair.object_type == "currency_pair"
    assert read_pair.volume == Decimal("0.12345678")
    assert {i.object_type for i in read_stocks} == {"instrument"}
    assert all(type(i.volume) is Decimal and i.volume == 1 for i in read_stocks)


def test_an_items_open_price_and_total_return_stay_in_raw_named_in_the_docstring():
    sent = {"open_price": None, "total_return_percentage": None}

    assert_kept_in_raw(WatchlistItem, build(WatchlistItem, sent), sent)


# Every items page, a failed page raising, no items


def test_every_items_page_is_read_in_order(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1), item(ITEM_2)], [item(ITEM_3)])

    result = client.get_watchlist_by_name("Tech")

    assert [i.id for i in result] == [ITEM_1, ITEM_2, ITEM_3]
    assert sent(http) == [f"GET {LISTS_URL}", items_request(LIST_1), f"GET {items_link(LIST_1, 2)}"]


def test_a_failed_items_page_raises(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech")])
    http.get(
        ITEMS_URL,
        query={"list_id": LIST_1},
        json={"next": items_link(LIST_1, 2), "results": [item(ITEM_1)]},
    )
    http.get(ITEMS_URL, query={"list_id": LIST_1, "cursor": "2"}, status=500, body="synthetic")

    with pytest.raises(RequestRefusedError) as excinfo:
        client.get_watchlist_by_name("Tech")

    assert excinfo.value.status == 500
    assert len(http.calls) == 3


def test_a_list_with_no_items_reads_an_empty_list(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [])

    assert client.get_watchlist_by_name("Tech") == []


# An item with only its four ids reads


def test_an_item_with_only_its_ids_reads(client: Client, http: HttpMock):
    sparse = {"id": ITEM_1, "list_id": LIST_1, "object_id": "synthetic-object", "object_type": "x"}
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [sparse])

    (only,) = client.get_watchlist_by_name("Tech")

    assert (only.id, only.list_id, only.object_id, only.object_type) == (
        ITEM_1,
        LIST_1,
        "synthetic-object",
        "x",
    )
    others = [*TEXT_FIELDS[4:], *NUMBER_FIELDS, *COUNT_FIELDS, "holdings", "created_at"]
    assert [getattr(only, field) for field in others] == [None] * len(others)
    assert only.raw == sparse


# An unreadable value raises naming the model and field


@pytest.mark.parametrize(
    ("override", "field"),
    [
        pytest.param({"volume": "a lot"}, "volume", id="volume"),
        pytest.param({"price": "a lot"}, "price", id="price"),
    ],
)
def test_an_unreadable_item_raises_naming_the_field(
    client: Client, http: HttpMock, override: dict[str, Any], field: str
):
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1), item(ITEM_2, **override)])

    with pytest.raises(UnreadableFieldError, match=rf"^WatchlistItem\.{field}: "):
        client.get_watchlist_by_name("Tech")


# An unknown name raises after the lists GET only


def test_an_unknown_name_raises_after_the_lists_read(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech"), watchlist(LIST_2, "Energy")])
    register_items(http, LIST_1, [item(ITEM_1)])

    with pytest.raises(UnknownWatchlistError) as excinfo:
        client.get_watchlist_by_name("Retail")

    error = excinfo.value
    assert error.name == "Retail"
    assert str(error) == "no watchlist is named 'Retail'"
    assert repr("Retail") in str(error)
    assert isinstance(error, GreenrobinStocksError)
    assert greenrobin_stocks.UnknownWatchlistError is UnknownWatchlistError
    assert sent(http) == [f"GET {LISTS_URL}"]


# Names match exactly, letter case and spaces included


@pytest.mark.parametrize("name", ["tech", "Tech ", " Tech", "TECH"])
def test_a_near_name_matches_no_list(client: Client, http: HttpMock, name: str):
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1)])

    with pytest.raises(UnknownWatchlistError) as excinfo:
        client.get_watchlist_by_name(name)

    assert excinfo.value.name == name
    assert len(http.calls) == 1


def test_the_exact_name_matches_its_list(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_2, "tech"), watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1)])

    assert [i.id for i in client.get_watchlist_by_name("Tech")] == [ITEM_1]
    assert sent(http)[1] == items_request(LIST_1)


def test_a_list_on_a_later_page_is_found(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_2, "Energy")], [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1)])

    assert [i.id for i in client.get_watchlist_by_name("Tech")] == [ITEM_1]


# A name two lists share raises, before any items request


def test_a_shared_name_raises_before_any_items_request(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech"), watchlist(LIST_2, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1)])

    with pytest.raises(AmbiguousWatchlistError) as excinfo:
        client.get_watchlist_by_name("Tech")

    error = excinfo.value
    assert error.name == "Tech"
    assert str(error) == "several watchlists are named 'Tech': rename one of them in Robinhood"
    assert isinstance(error, GreenrobinStocksError)
    assert greenrobin_stocks.AmbiguousWatchlistError is AmbiguousWatchlistError
    assert sent(http) == [f"GET {LISTS_URL}"]


# A name that isn't a non-empty str raises before any request


@pytest.mark.parametrize("name", [None, 1, b"Tech"], ids=["none", "int", "bytes"])
def test_a_name_that_is_not_a_string_raises_before_any_request(
    client: Client, http: HttpMock, name: object
):
    register_lists(http, [watchlist(LIST_1, "Tech")])

    with pytest.raises(TypeError, match=rf"^name must be a str, not {type(name).__name__}$"):
        client.get_watchlist_by_name(name)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


def test_an_empty_name_raises_before_any_request(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "")])

    with pytest.raises(ValueError, match=r"^name must not be empty$"):
        client.get_watchlist_by_name("")

    assert http.calls == []


# A matched list without its id can't be read


@pytest.mark.parametrize("absent", [REMOVED, None, ""], ids=["removed", "null", "empty"])
def test_a_matched_list_without_an_id_raises(client: Client, http: HttpMock, absent: object):
    register_lists(http, [watchlist(LIST_1, "Tech", id=absent)])

    with pytest.raises(IncompleteResponseError) as excinfo:
        client.get_watchlist_by_name("Tech")

    assert excinfo.value.field == "id"
    assert excinfo.value.subject == "Tech"
    assert len(http.calls) == 1


def test_a_failed_lists_read_raises_with_no_items_request(client: Client, http: HttpMock):
    http.get(LISTS_URL, query={}, status=500, body="synthetic")
    register_items(http, LIST_1, [item(ITEM_1)])

    with pytest.raises(RequestRefusedError) as excinfo:
        client.get_watchlist_by_name("Tech")

    assert excinfo.value.status == 500
    assert sent(http) == [f"GET {LISTS_URL}"]


# The resolution every edit and the list management use returns the matched list's id


def test_the_resolution_returns_the_matched_lists_id(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_2, "Energy"), watchlist(LIST_1, "Tech")])

    list_id = run_routine(client, resolve_list_id(client._state, "Tech"))

    assert list_id == LIST_1
    assert sent(http) == [f"GET {LISTS_URL}"]


def test_the_resolution_refuses_a_matched_list_without_an_id(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech", id=None)])

    with pytest.raises(IncompleteResponseError) as excinfo:
        run_routine(client, resolve_list_id(client._state, "Tech"))

    assert (excinfo.value.field, excinfo.value.subject) == ("id", "Tech")
    assert len(http.calls) == 1


# Only the list named is read into a model, so another list's record stops nothing


def test_another_lists_unreadable_record_stops_nothing(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_2, "Energy", created_at="x"), watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1)])

    assert run_routine(client, resolve_list_id(client._state, "Tech")) == LIST_1
    assert [i.id for i in client.get_watchlist_by_name("Tech")] == [ITEM_1]


def test_the_named_lists_unreadable_record_raises(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_2, "Energy"), watchlist(LIST_1, "Tech", created_at="x")])
    register_items(http, LIST_1, [item(ITEM_1)])

    with pytest.raises(UnreadableFieldError, match=r"^Watchlist\.created_at: "):
        client.get_watchlist_by_name("Tech")

    assert sent(http) == [f"GET {LISTS_URL}"]


def test_a_shared_name_raises_without_reading_either_list(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech", created_at="x"), watchlist(LIST_2, "Tech")])

    with pytest.raises(AmbiguousWatchlistError):
        run_routine(client, resolve_list_id(client._state, "Tech"))


@pytest.mark.parametrize(
    ("record", "message"),
    [
        pytest.param(
            watchlist(LIST_2, display_name=5),
            rf"^Watchlist\.display_name: expected a string; {re.escape(ANSWER_CLAUSE)}$",
            id="name",
        ),
        pytest.param(
            5,
            rf"^Watchlist: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
            id="not-an-object",
        ),
    ],
)
def test_a_record_whose_name_cant_be_read_raises(
    client: Client, http: HttpMock, record: object, message: str
):
    register_lists(http, [watchlist(LIST_1, "Tech"), record])  # pyright: ignore[reportArgumentType]

    with pytest.raises(UnreadableFieldError, match=message):
        run_routine(client, resolve_list_id(client._state, "Tech"))


# A client not logged in sends nothing


@pytest.mark.parametrize("name", ["Tech", None], ids=["name", "refused-name"])
def test_a_client_not_logged_in_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: object
):
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1)])

    with pytest.raises(LoginRequiredError):
        logged_out_client.get_watchlist_by_name(name)  # pyright: ignore[reportArgumentType]

    assert http.calls == []
