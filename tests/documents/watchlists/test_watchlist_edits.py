"""Adding and removing symbols: one POST per symbol, refused before any POST.

Every case registers the replies a wrong implementation would reach for (the quotes, the
POSTs), so a refusal is proved by what was not sent, not by a missing registration.
"""

import logging
import re
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AmbiguousWatchlistError,
    Client,
    ConnectionFailedError,
    GreenrobinStocksError,
    IncompleteResponseError,
    LoginRequiredError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    SymbolsNotInWatchlistError,
    UnknownSymbolError,
    UnknownSymbolsError,
    UnknownWatchlistError,
    UnreadableFieldError,
    WatchlistEdit,
    WatchlistKindError,
)
from tests.conftest import HttpMock, posts
from tests.documents.watchlists.support import (
    AAPL_ID,
    ITEM_1,
    ITEM_2,
    ITEM_3,
    ITEMS_URL,
    LIST_1,
    LIST_2,
    LISTS_URL,
    MSFT_ID,
    QUOTES_URL,
    edit_body,
    edit_reply,
    instrument_item,
    option_watchlist,
    quote,
    register_items,
    register_lists,
    register_quotes,
    watchlist,
)
from tests.support import ANSWER_CLAUSE, REMOVED

pytestmark = pytest.mark.unit

EDITS = [
    pytest.param("post_symbols_to_watchlist", "create", id="post"),
    pytest.param("delete_symbols_from_watchlist", "delete", id="delete"),
]
EDIT_METHODS = [
    pytest.param("post_symbols_to_watchlist", id="post"),
    pytest.param("delete_symbols_from_watchlist", id="delete"),
]
ADDITION = [pytest.param("post_symbols_to_watchlist", id="post")]

ZYX_ID = "a0000000-0000-4000-8000-00000000aa03"
XYZ_ID = "a0000000-0000-4000-8000-00000000aa04"
XYZ_NEW_ID = "a0000000-0000-4000-8000-00000000aa05"
OTHER_ID = "a0000000-0000-4000-8000-00000000aa06"
IDS = {"AAPL": AAPL_ID, "MSFT": MSFT_ID, "ZYX": ZYX_ID}


def requests_sent(http: HttpMock) -> list[tuple[str, str, dict[str, str]]]:
    """Each request as its method, its URL without the query, and its query."""
    return [
        (
            call.request.method,
            str(call.request.url).split("?", maxsplit=1)[0],
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


def lists_named_l(http: HttpMock) -> None:
    """Two lists, the second named ``"L"``."""
    register_lists(http, [watchlist(LIST_2, "Other"), watchlist(LIST_1, "L")])


def known_symbols(http: HttpMock, symbols: list[str]) -> None:
    """Each symbol known to the quotes read and held by list ``"L"``, under one instrument.

    An addition reads the quotes, a removal the list's items; both are registered, so each
    case proves which read an edit sends.
    """
    register_quotes(http, symbols, [quote(symbol, IDS[symbol]) for symbol in symbols])
    item_ids = [ITEM_1, ITEM_2, ITEM_3]
    register_items(
        http,
        LIST_1,
        [
            instrument_item(symbol, IDS[symbol], item_id)
            for symbol, item_id in zip(symbols, item_ids, strict=False)
        ],
    )


def edit_replies(http: HttpMock, count: int = 3) -> None:
    """``count`` POST replies, one more than any case sends, so an extra POST is answered."""
    for number in range(1, count + 1):
        http.post(ITEMS_URL, json=edit_reply(number))


def edit(client: Client, method: str, *args: Any, **kwargs: Any) -> Any:
    return getattr(client, method)(*args, **kwargs)


LISTS_GET: tuple[str, str, dict[str, str]] = ("GET", LISTS_URL, {})
ITEMS_GET: tuple[str, str, dict[str, str]] = ("GET", ITEMS_URL, {"list_id": LIST_1})


def quotes_get(symbols: str) -> tuple[str, str, dict[str, str]]:
    return ("GET", QUOTES_URL, {"symbols": symbols})


def lookup_get(operation: str, symbols: str) -> tuple[str, str, dict[str, str]]:
    """The read an edit resolves its symbols with: the quotes to add, the list's items to remove."""
    return quotes_get(symbols) if operation == "create" else ITEMS_GET


# After the reads, one POST per symbol, in order, with the exact body


@pytest.mark.parametrize(("method", "operation"), EDITS)
def test_an_edit_posts_one_item_per_symbol_in_order(
    client: Client, http: HttpMock, method: str, operation: str
):
    lists_named_l(http)
    known_symbols(http, ["AAPL", "MSFT"])
    edit_replies(http)

    result: list[WatchlistEdit | None] = edit(client, method, ["AAPL", "MSFT"], name="L")

    assert requests_sent(http) == [
        LISTS_GET,
        lookup_get(operation, "AAPL,MSFT"),
        ("POST", ITEMS_URL, {}),
        ("POST", ITEMS_URL, {}),
    ]
    assert posts(http) == [
        ("POST", ITEMS_URL, edit_body(LIST_1, AAPL_ID, operation)),
        ("POST", ITEMS_URL, edit_body(LIST_1, MSFT_ID, operation)),
    ]
    assert isinstance(result, list)
    assert [type(entry) for entry in result] == [WatchlistEdit, WatchlistEdit]
    assert [entry.raw for entry in result if entry is not None] == [edit_reply(1), edit_reply(2)]


@pytest.mark.parametrize("method", EDIT_METHODS)
def test_a_call_without_a_name_raises_and_sends_nothing(
    client: Client, http: HttpMock, method: str
):
    register_lists(http, [watchlist(LIST_2, "Other"), watchlist(LIST_1, "My First List")])
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(TypeError, match=r"required keyword-only argument: 'name'$"):
        edit(client, method, ["AAPL"])

    assert http.calls == []


# A reply with no body is None in its place


@pytest.mark.parametrize("status", [204, 200])
@pytest.mark.parametrize("method", EDIT_METHODS)
def test_a_reply_with_no_body_is_none_in_its_place(
    client: Client, http: HttpMock, method: str, status: int
):
    lists_named_l(http)
    known_symbols(http, ["AAPL", "MSFT"])
    http.post(ITEMS_URL, status=status, body=b"")
    edit_replies(http)

    result = edit(client, method, ["AAPL", "MSFT"], name="L")

    assert result[0] is None
    assert type(result[1]) is WatchlistEdit
    assert result[1].raw == edit_reply(1)
    assert len(posts(http)) == 2


# A reply that is JSON but not an object raises after its POST


@pytest.mark.parametrize(("method", "operation"), EDITS)
def test_a_reply_that_is_not_an_object_raises_after_its_post(
    client: Client, http: HttpMock, method: str, operation: str
):
    lists_named_l(http)
    known_symbols(http, ["AAPL", "MSFT"])
    http.post(ITEMS_URL, json=[1])
    edit_replies(http)

    with pytest.raises(
        UnreadableFieldError,
        match=rf"^WatchlistEdit: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
    ):
        edit(client, method, ["AAPL", "MSFT"], name="L")

    assert posts(http) == [("POST", ITEMS_URL, edit_body(LIST_1, AAPL_ID, operation))]


# An unknown or shared list name raises, and nothing is posted


@pytest.mark.parametrize("method", EDIT_METHODS)
def test_an_unknown_list_name_raises_and_posts_nothing(client: Client, http: HttpMock, method: str):
    lists_named_l(http)
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(UnknownWatchlistError) as excinfo:
        edit(client, method, ["AAPL"], name="Nope")

    assert excinfo.value.name == "Nope"
    assert "'Nope'" in str(excinfo.value)
    assert requests_sent(http) == [LISTS_GET]


@pytest.mark.parametrize("method", EDIT_METHODS)
def test_a_shared_list_name_raises_and_posts_nothing(client: Client, http: HttpMock, method: str):
    register_lists(http, [watchlist(LIST_1, "L"), watchlist(LIST_2, "L")])
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(AmbiguousWatchlistError) as excinfo:
        edit(client, method, ["AAPL"], name="L")

    assert excinfo.value.name == "L"
    assert requests_sent(http) == [LISTS_GET]


@pytest.mark.parametrize("method", EDIT_METHODS)
def test_an_options_watchlist_raises_and_posts_nothing(client: Client, http: HttpMock, method: str):
    register_lists(http, [watchlist(LIST_2, "Other"), option_watchlist(LIST_1, "L")])
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(WatchlistKindError) as excinfo:
        edit(client, method, ["AAPL"], name="L")

    assert (excinfo.value.name, excinfo.value.options) == ("L", True)
    assert str(excinfo.value) == str(WatchlistKindError("L", options=True))
    assert requests_sent(http) == [LISTS_GET]


@pytest.mark.parametrize("method", EDIT_METHODS)
def test_no_symbols_for_an_options_watchlist_sends_nothing(
    client: Client, http: HttpMock, method: str
):
    register_lists(http, [option_watchlist(LIST_1, "L")])
    edit_replies(http)

    assert edit(client, method, [], name="L") == []
    assert http.calls == []


# An addition's unknown symbols raise, naming every one, and nothing is posted, not even AAPL;
# the list holding them doesn't matter: an addition reads the quotes, not the list's items


@pytest.mark.parametrize("method", ADDITION)
def test_unknown_symbols_raise_naming_each_and_post_nothing(
    client: Client, http: HttpMock, method: str
):
    lists_named_l(http)
    register_quotes(http, ["AAPL", "ZZZZ", "YYYY"], [quote("AAPL", AAPL_ID), None, None])
    held = ["AAPL", "ZZZZ", "YYYY"]
    register_items(http, LIST_1, [instrument_item(symbol, ZYX_ID) for symbol in held])
    edit_replies(http)

    with pytest.raises(UnknownSymbolError) as excinfo:
        edit(client, method, ["AAPL", "ZZZZ", "YYYY"], name="L")

    error = excinfo.value
    assert type(error) is UnknownSymbolsError
    assert (error.symbols, error.symbol) == (("ZZZZ", "YYYY"), "ZZZZ")
    assert str(error) == (
        "Robinhood doesn't know the symbols 'ZZZZ', 'YYYY'; the watchlist was not changed"
    )
    assert isinstance(error, GreenrobinStocksError)
    assert greenrobin_stocks.UnknownSymbolsError is UnknownSymbolsError
    assert requests_sent(http) == [LISTS_GET, quotes_get("AAPL,ZZZZ,YYYY")]
    assert posts(http) == []


@pytest.mark.parametrize("method", ADDITION)
def test_inactive_symbols_raise_naming_each_and_post_nothing(
    client: Client, http: HttpMock, method: str
):
    lists_named_l(http)
    register_items(http, LIST_1, [instrument_item(symbol, ZYX_ID) for symbol in ["ZZZZ", "YYYY"]])
    register_quotes(
        http,
        ["ZZZZ", "YYYY"],
        status=400,
        json={"inactive_instruments": ["https://api.robinhood.com/instruments/synthetic/"]},
    )
    edit_replies(http)

    with pytest.raises(UnknownSymbolsError) as excinfo:
        edit(client, method, ["ZZZZ", "YYYY"], name="L")

    assert excinfo.value.symbols == ("ZZZZ", "YYYY")
    assert posts(http) == []


# A removal resolves its symbols against the list's own items, never the quotes


def test_a_held_symbol_whose_quote_is_null_is_removed_by_its_object_id(
    client: Client, http: HttpMock
):
    lists_named_l(http)
    register_quotes(http, ["XYZ"], [None])
    register_items(http, LIST_1, [instrument_item("XYZ", XYZ_ID)])
    edit_replies(http)

    result = client.delete_symbols_from_watchlist("XYZ", name="L")

    assert requests_sent(http) == [LISTS_GET, ITEMS_GET, ("POST", ITEMS_URL, {})]
    assert posts(http) == [("POST", ITEMS_URL, edit_body(LIST_1, XYZ_ID, "delete"))]
    assert [entry.raw for entry in result if entry is not None] == [edit_reply(1)]


@pytest.mark.parametrize(
    ("asked", "unheld", "message"),
    [
        pytest.param(
            ["AAPL", "ZZZZ", "YYYY"],
            ("ZZZZ", "YYYY"),
            "the watchlist 'L' doesn't hold the symbols 'ZZZZ', 'YYYY'; it was not changed",
            id="two",
        ),
        pytest.param(
            ["ZZZZ", "AAPL"],
            ("ZZZZ",),
            "the watchlist 'L' doesn't hold the symbol 'ZZZZ'; it was not changed",
            id="one",
        ),
    ],
)
def test_a_symbol_the_list_does_not_hold_raises_symbols_not_in_watchlist_and_posts_nothing(
    client: Client, http: HttpMock, asked: list[str], unheld: tuple[str, ...], message: str
):
    lists_named_l(http)
    register_quotes(http, asked, [quote(symbol, ZYX_ID) for symbol in asked])
    register_items(http, LIST_1, [instrument_item("AAPL", AAPL_ID)])
    edit_replies(http)

    with pytest.raises(SymbolsNotInWatchlistError) as excinfo:
        client.delete_symbols_from_watchlist(asked, name="L")

    error = excinfo.value
    assert type(error) is SymbolsNotInWatchlistError
    assert vars(error) == {"name": "L", "symbols": unheld}
    assert str(error) == message
    assert greenrobin_stocks.SymbolsNotInWatchlistError is SymbolsNotInWatchlistError
    # ``except UnknownSymbolError`` around a removal doesn't catch it.
    assert not isinstance(error, UnknownSymbolError)
    assert requests_sent(http) == [LISTS_GET, ITEMS_GET]
    assert posts(http) == []


def test_each_object_id_held_under_a_symbol_is_removed_once_in_list_order(
    client: Client, http: HttpMock
):
    lists_named_l(http)
    register_items(
        http,
        LIST_1,
        [
            instrument_item("XYZ", XYZ_ID, ITEM_1),
            instrument_item("AAPL", AAPL_ID, ITEM_2),
            instrument_item("XYZ", XYZ_NEW_ID, ITEM_3),
            instrument_item("AAPL", AAPL_ID, "17e30000-0000-4000-8000-000000000004"),
        ],
    )
    edit_replies(http, 4)

    result = client.delete_symbols_from_watchlist(["AAPL", "XYZ"], name="L")

    assert posts(http) == [
        ("POST", ITEMS_URL, edit_body(LIST_1, AAPL_ID, "delete")),
        ("POST", ITEMS_URL, edit_body(LIST_1, XYZ_ID, "delete")),
        ("POST", ITEMS_URL, edit_body(LIST_1, XYZ_NEW_ID, "delete")),
    ]
    assert len(result) == 3


def test_items_without_a_symbol_or_of_another_kind_are_skipped(client: Client, http: HttpMock):
    lists_named_l(http)
    register_items(
        http,
        LIST_1,
        [
            instrument_item(REMOVED, REMOVED, ITEM_1),
            instrument_item(None, OTHER_ID, ITEM_2),
            instrument_item("", OTHER_ID, ITEM_3),
            instrument_item(
                "XYZ",
                OTHER_ID,
                "17e30000-0000-4000-8000-000000000004",
                object_type="option_strategy",
            ),
            instrument_item("XYZ", XYZ_ID, "17e30000-0000-4000-8000-000000000005"),
        ],
    )
    edit_replies(http)

    result = client.delete_symbols_from_watchlist(["XYZ"], name="L")

    assert posts(http) == [("POST", ITEMS_URL, edit_body(LIST_1, XYZ_ID, "delete"))]
    assert len(result) == 1


@pytest.mark.parametrize("object_id", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_a_held_item_without_an_object_id_raises_and_posts_nothing(
    client: Client, http: HttpMock, object_id: object
):
    lists_named_l(http)
    register_items(
        http,
        LIST_1,
        [instrument_item("AAPL", AAPL_ID, ITEM_1), instrument_item("XYZ", object_id, ITEM_2)],
    )
    edit_replies(http)

    with pytest.raises(IncompleteResponseError) as excinfo:
        client.delete_symbols_from_watchlist(["AAPL", "XYZ"], name="L")

    assert (excinfo.value.field, excinfo.value.subject) == ("object_id", "XYZ")
    assert posts(http) == []


def test_the_items_are_read_over_every_page(client: Client, http: HttpMock):
    lists_named_l(http)
    register_items(
        http,
        LIST_1,
        [instrument_item("AAPL", AAPL_ID, ITEM_1)],
        [instrument_item("XYZ", XYZ_ID, ITEM_2)],
    )
    edit_replies(http)

    client.delete_symbols_from_watchlist(["XYZ", "AAPL"], name="L")

    assert requests_sent(http)[:3] == [
        LISTS_GET,
        ITEMS_GET,
        ("GET", ITEMS_URL, {"list_id": LIST_1, "cursor": "2"}),
    ]
    assert posts(http) == [
        ("POST", ITEMS_URL, edit_body(LIST_1, XYZ_ID, "delete")),
        ("POST", ITEMS_URL, edit_body(LIST_1, AAPL_ID, "delete")),
    ]


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param({"status": 500, "body": "synthetic"}, id="500"),
        pytest.param({"body": httpx2.ReadTimeout("synthetic timeout")}, id="timeout"),
    ],
)
def test_a_failed_items_read_raises_and_posts_nothing(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    lists_named_l(http)
    http.get(ITEMS_URL, query={"list_id": LIST_1}, **reply)
    edit_replies(http)

    with pytest.raises(RequestFailedError):
        client.delete_symbols_from_watchlist(["AAPL"], name="L")

    assert requests_sent(http) == [LISTS_GET, ITEMS_GET]
    assert posts(http) == []


# Symbols taken as the market data reads take them; one POST per distinct symbol


@pytest.mark.parametrize(("method", "operation"), EDITS)
def test_one_symbol_as_a_string_is_normalized(
    client: Client, http: HttpMock, method: str, operation: str
):
    lists_named_l(http)
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    result = edit(client, method, " aapl", name="L")

    assert requests_sent(http)[1] == lookup_get(operation, "AAPL")
    assert posts(http) == [("POST", ITEMS_URL, edit_body(LIST_1, AAPL_ID, operation))]
    assert len(result) == 1


@pytest.mark.parametrize(("method", "operation"), EDITS)
def test_repeated_symbols_post_once_each_in_the_order_first_asked(
    client: Client, http: HttpMock, method: str, operation: str
):
    lists_named_l(http)
    known_symbols(http, ["AAPL", "MSFT"])
    edit_replies(http)

    result = edit(client, method, [" aapl", "AAPL", "msft", "Aapl"], name="L")

    assert requests_sent(http)[1] == lookup_get(operation, "AAPL,MSFT")
    assert posts(http) == [
        ("POST", ITEMS_URL, edit_body(LIST_1, AAPL_ID, operation)),
        ("POST", ITEMS_URL, edit_body(LIST_1, MSFT_ID, operation)),
    ]
    assert len(result) == 2


@pytest.mark.parametrize(
    ("input_symbols", "error", "message"),
    [
        pytest.param([1], TypeError, r"^input_symbols\[0\] must be a str, not int$", id="int"),
        pytest.param(
            ["AAPL", None],
            TypeError,
            r"^input_symbols\[1\] must be a str, not NoneType$",
            id="none",
        ),
        pytest.param(
            ["  "], ValueError, r"^input_symbols\[0\] must not be empty or blank$", id="blank"
        ),
        pytest.param(
            "  ", ValueError, r"^input_symbols must not be empty or blank$", id="blank-str"
        ),
        pytest.param(
            5, TypeError, r"^input_symbols must be a str or an iterable of str, not int$", id="int5"
        ),
    ],
)
@pytest.mark.parametrize("method", EDIT_METHODS)
def test_a_refused_symbol_raises_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures and cases
    client: Client,
    http: HttpMock,
    method: str,
    input_symbols: object,
    error: type[Exception],
    message: str,
):
    lists_named_l(http)
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(error, match=message):
        edit(client, method, input_symbols, name="L")

    assert http.calls == []


# No symbols, nothing sent


@pytest.mark.parametrize("input_symbols", [[], ()], ids=["list", "tuple"])
@pytest.mark.parametrize("method", EDIT_METHODS)
def test_no_symbols_sends_nothing_and_returns_an_empty_list(
    client: Client, http: HttpMock, method: str, input_symbols: object
):
    lists_named_l(http)
    edit_replies(http)

    assert edit(client, method, input_symbols, name="L") == []
    assert http.calls == []


# The list name is checked before any request


@pytest.mark.parametrize("name", [None, 1, b"L"], ids=["none", "int", "bytes"])
@pytest.mark.parametrize("method", EDIT_METHODS)
def test_a_name_that_is_not_a_string_raises_before_any_request(
    client: Client, http: HttpMock, method: str, name: object
):
    lists_named_l(http)
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(TypeError, match=rf"^name must be a str, not {type(name).__name__}$"):
        edit(client, method, ["AAPL"], name=name)

    assert http.calls == []


@pytest.mark.parametrize("input_symbols", [["AAPL"], []], ids=["symbols", "no-symbols"])
@pytest.mark.parametrize("method", EDIT_METHODS)
def test_an_empty_name_raises_before_any_request(
    client: Client, http: HttpMock, method: str, input_symbols: list[str]
):
    lists_named_l(http)
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(ValueError, match=r"^name must not be empty$"):
        edit(client, method, input_symbols, name="")

    assert http.calls == []


# A failed POST raises, is sent once, and no later symbol is sent


@pytest.mark.parametrize(
    ("reply", "expected", "answered"),
    [
        pytest.param({"status": 403, "json": {"detail": "synthetic"}}, RequestRefusedError, True),
        pytest.param({"status": 500, "body": "synthetic"}, RequestRefusedError, True),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, False, id="t"
        ),
        pytest.param(
            {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, False, id="c"
        ),
    ],
)
@pytest.mark.parametrize(("method", "operation"), EDITS)
def test_a_failed_post_raises_and_stops_the_edit(  # noqa: PLR0913, PLR0917 -- pytest fixtures and cases
    client: Client,
    http: HttpMock,
    method: str,
    operation: str,
    reply: dict[str, Any],
    expected: type[RequestFailedError],
    answered: bool,
):
    lists_named_l(http)
    known_symbols(http, ["AAPL", "MSFT", "ZYX"])
    http.post(ITEMS_URL, json=edit_reply(1))
    http.post(ITEMS_URL, **reply)
    http.post(ITEMS_URL, json=edit_reply(3))

    with pytest.raises(expected) as excinfo:
        edit(client, method, ["AAPL", "MSFT", "ZYX"], name="L")

    assert type(excinfo.value) is expected
    assert posts(http) == [
        ("POST", ITEMS_URL, edit_body(LIST_1, AAPL_ID, operation)),
        ("POST", ITEMS_URL, edit_body(LIST_1, MSFT_ID, operation)),
    ]
    if answered:
        error = excinfo.value
        assert isinstance(error, RequestRefusedError)
        assert error.status == reply["status"]
        assert error.body == reply.get("json", reply.get("body"))


# A failure after an answered POST carries one note naming the symbols done; the verb is the
# operation's, and a symbol with only some of its items removed is named as partly removed

FAILURES = [
    pytest.param({"status": 500, "body": "synthetic"}, RequestRefusedError, id="500"),
    pytest.param(
        {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="timeout"
    ),
    pytest.param({"json": [1]}, UnreadableFieldError, id="not-an-object"),
]
VERBS = {"create": "added", "delete": "removed"}


def progress(error: BaseException) -> list[tuple[str, list[str]]]:
    """The last note's sentences, each as its words before the colon and the symbols it quotes."""
    note = error.__notes__[-1]
    return [
        (head.lower(), re.findall(r"'([^']*)'", symbols))
        for head, symbols in re.findall(r"([A-Za-z][^:']*):((?: ?'[^']*',?)+)\.", note)
    ]


@pytest.mark.parametrize(("reply", "expected"), FAILURES)
@pytest.mark.parametrize(("method", "operation"), EDITS)
def test_a_failure_after_an_answered_post_notes_the_symbols_done(  # noqa: PLR0913, PLR0917 -- pytest fixtures and cases
    client: Client,
    http: HttpMock,
    method: str,
    operation: str,
    reply: dict[str, Any],
    expected: type[Exception],
):
    lists_named_l(http)
    known_symbols(http, ["AAPL", "MSFT", "ZYX"])
    http.post(ITEMS_URL, json=edit_reply(1))
    http.post(ITEMS_URL, **reply)
    http.post(ITEMS_URL, json=edit_reply(3))

    with pytest.raises(expected) as excinfo:
        edit(client, method, ["AAPL", "MSFT", "ZYX"], name="L")

    error = excinfo.value
    assert type(error) is expected
    assert len(error.__notes__) == 1
    [(head, symbols)] = progress(error)
    assert VERBS[operation] in head
    assert "partly" not in head
    assert symbols == ["AAPL"]
    assert len(posts(http)) == 2


@pytest.mark.parametrize(("reply", "expected"), FAILURES)
@pytest.mark.parametrize("method", EDIT_METHODS)
def test_a_failure_of_the_first_post_carries_no_progress_note(
    client: Client, http: HttpMock, method: str, reply: dict[str, Any], expected: type[Exception]
):
    lists_named_l(http)
    known_symbols(http, ["AAPL", "MSFT", "ZYX"])
    http.post(ITEMS_URL, **reply)
    edit_replies(http)

    with pytest.raises(expected) as excinfo:
        edit(client, method, ["AAPL", "MSFT", "ZYX"], name="L")

    assert getattr(excinfo.value, "__notes__", []) == []
    assert len(posts(http)) == 1


@pytest.mark.parametrize(
    ("asked", "done"),
    [
        pytest.param(["AAPL", "XYZ"], ["AAPL"], id="after-another-symbol"),
        pytest.param(["XYZ"], [], id="alone"),
    ],
)
@pytest.mark.parametrize(("reply", "expected"), FAILURES)
def test_a_removal_failing_within_a_symbols_items_names_it_partly_removed(  # noqa: PLR0913, PLR0917 -- pytest fixtures and cases
    client: Client,
    http: HttpMock,
    reply: dict[str, Any],
    expected: type[Exception],
    asked: list[str],
    done: list[str],
):
    lists_named_l(http)
    register_items(
        http,
        LIST_1,
        [
            instrument_item("AAPL", AAPL_ID, ITEM_1),
            instrument_item("XYZ", XYZ_ID, ITEM_2),
            instrument_item("XYZ", XYZ_NEW_ID, ITEM_3),
        ],
    )
    for number in range(1, len(asked)):
        http.post(ITEMS_URL, json=edit_reply(number))
    http.post(ITEMS_URL, json=edit_reply(9))
    http.post(ITEMS_URL, **reply)
    edit_replies(http)

    with pytest.raises(expected) as excinfo:
        client.delete_symbols_from_watchlist(asked, name="L")

    error = excinfo.value
    assert len(error.__notes__) == 1
    noted = progress(error)
    assert [symbols for _head, symbols in noted] == ([done] if done else []) + [["XYZ"]]
    assert all("removed" in head for head, _symbols in noted)
    assert ["partly" in head for head, _symbols in noted] == [False] * bool(done) + [True]
    assert posts(http)[-1] == ("POST", ITEMS_URL, edit_body(LIST_1, XYZ_NEW_ID, "delete"))


# A failed lists read or symbols lookup raises, and nothing is posted


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param({"status": 500, "body": "synthetic"}, id="500"),
        pytest.param({"body": httpx2.ReadTimeout("synthetic timeout")}, id="timeout"),
    ],
)
@pytest.mark.parametrize("method", EDIT_METHODS)
def test_a_failed_lists_read_raises_and_posts_nothing(
    client: Client, http: HttpMock, method: str, reply: dict[str, Any]
):
    http.get(LISTS_URL, query={}, **reply)
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(RequestFailedError):
        edit(client, method, ["AAPL"], name="L")

    assert requests_sent(http) == [LISTS_GET]


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param({"status": 500, "body": "synthetic"}, id="500"),
        pytest.param({"body": httpx2.ReadTimeout("synthetic timeout")}, id="timeout"),
    ],
)
@pytest.mark.parametrize("method", ADDITION)
def test_a_failed_symbols_lookup_raises_and_posts_nothing(
    client: Client, http: HttpMock, method: str, reply: dict[str, Any]
):
    lists_named_l(http)
    register_quotes(http, ["AAPL"], **reply)
    edit_replies(http)

    with pytest.raises(RequestFailedError):
        edit(client, method, ["AAPL"], name="L")

    assert requests_sent(http) == [LISTS_GET, quotes_get("AAPL")]
    assert posts(http) == []


# A client not logged in sends nothing


@pytest.mark.parametrize("input_symbols", [["AAPL"], [1]], ids=["symbols", "refused-symbols"])
@pytest.mark.parametrize("method", EDIT_METHODS)
def test_a_client_not_logged_in_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, method: str, input_symbols: object
):
    lists_named_l(http)
    known_symbols(http, ["AAPL"])
    edit_replies(http)

    with pytest.raises(LoginRequiredError):
        edit(logged_out_client, method, input_symbols, name="L")

    assert http.calls == []


# The area logs nothing of its own


def test_the_edits_log_nothing_of_their_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    lists_named_l(http)
    known_symbols(http, ["AAPL"])
    http.post(ITEMS_URL, json=edit_reply(1))
    lists_named_l(http)
    known_symbols(http, ["AAPL"])
    http.post(ITEMS_URL, status=500, body="synthetic")

    with caplog.at_level(logging.DEBUG):
        client.post_symbols_to_watchlist(["AAPL"], name="L")
        with pytest.raises(RequestRefusedError):
            client.delete_symbols_from_watchlist(["AAPL"], name="L")

    names = {record.name for record in caplog.records}
    assert any(name.startswith("greenrobin_stocks._request") for name in names)
    assert not any(name.startswith("greenrobin_stocks._documents") for name in names)
