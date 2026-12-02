"""One options watchlist's items by name, and the kind check both name reads make.

The options item is synthetic (``support.option_item``): its keys and formats are those of the
one item a live read showed, its values made up.
"""

import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Client,
    OptionWatchlistItem,
    OptionWatchlistPrice,
    UnknownWatchlistError,
    UnreadableFieldError,
    WatchlistKindError,
)
from greenrobin_stocks._documents._watchlists.lists import is_option_watchlist, resolve_list
from greenrobin_stocks._documents._watchlists.models import Watchlist
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.documents.watchlists.support import (
    ITEM_1,
    ITEM_2,
    ITEM_3,
    ITEMS_URL,
    LIST_1,
    LIST_2,
    LISTS_URL,
    item,
    option_item,
    option_items_link,
    option_watchlist,
    register_items,
    register_lists,
    register_option_items,
    sent,
    watchlist,
)

pytestmark = pytest.mark.unit

UTC = datetime.UTC
OPTION_ITEMS_REQUEST = f"GET {ITEMS_URL}?list_id={LIST_1}&load_all_attributes=false"
TEXT_FIELDS = [
    "id",
    "list_id",
    "object_id",
    "object_type",
    "owner_type",
    "strategy",
    "strategy_code",
    "chain_symbol",
    "name",
]


# The options read: the lists, then the items with load_all_attributes=false


def test_an_options_watchlist_reads_its_items_as_models(client: Client, http: HttpMock):
    entry = option_item(ITEM_1, unknown_key="kept")
    register_lists(http, [watchlist(LIST_2, "Tech"), option_watchlist(LIST_1, "Options")])
    register_option_items(http, LIST_1, [entry])

    (only,) = client.get_option_watchlist_by_name("Options")

    assert sent(http) == [f"GET {LISTS_URL}", OPTION_ITEMS_REQUEST]
    assert type(only) is OptionWatchlistItem
    for field in TEXT_FIELDS:
        assert getattr(only, field) == entry[field], field
    assert only.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert only.updated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert only.weight == Decimal("1.5")
    for field, amount in (("open_price", "0.45"), ("open_price_without_tvm", "0.40")):
        price = getattr(only, field)
        assert type(price) is OptionWatchlistPrice, field
        assert type(price.amount) is Decimal, field
        assert price.amount == Decimal(amount), field
        assert (price.currency_code, price.currency_id) == (
            entry[field]["currency_code"],
            entry[field]["currency_id"],
        )
    assert only.raw == entry
    assert not hasattr(only, "unknown_key")


def test_every_page_is_read_by_following_each_link_as_given(client: Client, http: HttpMock):
    register_lists(http, [option_watchlist(LIST_1, "Options")])
    register_option_items(
        http, LIST_1, [option_item(ITEM_1), option_item(ITEM_2)], [option_item(ITEM_3)]
    )

    result = client.get_option_watchlist_by_name("Options")

    assert [i.id for i in result] == [ITEM_1, ITEM_2, ITEM_3]
    assert sent(http) == [
        f"GET {LISTS_URL}",
        OPTION_ITEMS_REQUEST,
        f"GET {option_items_link(LIST_1, 2)}",
    ]


def test_an_empty_options_watchlist_reads_an_empty_list(client: Client, http: HttpMock):
    register_lists(http, [option_watchlist(LIST_1, "Options")])
    register_option_items(http, LIST_1, [])

    assert client.get_option_watchlist_by_name("Options") == []


def test_an_unreadable_options_item_raises_naming_the_field(client: Client, http: HttpMock):
    register_lists(http, [option_watchlist(LIST_1, "Options")])
    register_option_items(http, LIST_1, [option_item(ITEM_1, weight="a lot")])

    with pytest.raises(UnreadableFieldError, match=r"^OptionWatchlistItem\.weight: "):
        client.get_option_watchlist_by_name("Options")


def test_an_unknown_name_raises_after_the_lists_read(client: Client, http: HttpMock):
    register_lists(http, [option_watchlist(LIST_1, "Options")])
    register_option_items(http, LIST_1, [option_item(ITEM_1)])

    with pytest.raises(UnknownWatchlistError):
        client.get_option_watchlist_by_name("Retail")

    assert sent(http) == [f"GET {LISTS_URL}"]


# Each name read refuses the other kind after the lists read, with no items read


def test_the_options_read_refuses_a_list_of_another_kind(client: Client, http: HttpMock):
    register_lists(http, [watchlist(LIST_1, "Tech")])
    register_items(http, LIST_1, [item(ITEM_1)])
    register_option_items(http, LIST_1, [option_item(ITEM_1)])

    with pytest.raises(WatchlistKindError) as raised:
        client.get_option_watchlist_by_name("Tech")

    assert (raised.value.name, raised.value.options, raised.value.edit) == ("Tech", False, False)
    assert "get_watchlist_by_name" in str(raised.value)
    assert sent(http) == [f"GET {LISTS_URL}"]


def test_the_items_read_refuses_an_options_watchlist(client: Client, http: HttpMock):
    register_lists(http, [option_watchlist(LIST_1, "Options")])
    register_items(http, LIST_1, [item(ITEM_1)])
    register_option_items(http, LIST_1, [option_item(ITEM_1)])

    with pytest.raises(WatchlistKindError) as raised:
        client.get_watchlist_by_name("Options")

    assert (raised.value.name, raised.value.options, raised.value.edit) == ("Options", True, False)
    assert "get_option_watchlist_by_name" in str(raised.value)
    assert sent(http) == [f"GET {LISTS_URL}"]


# The kind test: allowed_object_types is exactly ["option_strategy"]


@pytest.mark.parametrize(
    ("allowed", "options"),
    [
        pytest.param(["option_strategy"], True, id="options"),
        pytest.param(["instrument", "option_strategy"], False, id="mixed"),
        pytest.param(["instrument"], False, id="instruments"),
        pytest.param([], False, id="empty"),
        pytest.param(None, False, id="null"),
        pytest.param("option_strategy", False, id="a-string"),
    ],
)
def test_an_options_watchlist_allows_only_option_strategies(allowed: object, options: bool):
    record = build(Watchlist, watchlist(LIST_1, "L", allowed_object_types=allowed))

    assert is_option_watchlist(record) is options


def test_a_list_without_allowed_object_types_is_not_an_options_watchlist():
    entry = watchlist(LIST_1, "L")
    del entry["allowed_object_types"]

    assert is_option_watchlist(build(Watchlist, entry)) is False


# The resolution returns the matched list's id and record


def test_the_resolution_returns_the_matched_lists_id_and_record(client: Client, http: HttpMock):
    named = option_watchlist(LIST_1, "Options")
    register_lists(http, [watchlist(LIST_2, "Tech"), named])

    list_id, match = client._run(resolve_list(client._state, "Options"))

    assert list_id == LIST_1
    assert type(match) is Watchlist
    assert match.raw == named
    assert sent(http) == [f"GET {LISTS_URL}"]
