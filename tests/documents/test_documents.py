"""What each document and watchlist function sends, and what it makes of the reply, as they are today."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import documents
from tests.conftest import API, INSTRUMENT_ID, SYMBOL, HttpMock, posts

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("call", "operation"),
    [
        (documents.post_symbols_to_watchlist, "create"),
        (documents.delete_symbols_from_watchlist, "delete"),
    ],
    ids=["post_symbols_to_watchlist", "delete_symbols_from_watchlist"],
)
def test_watchlist_change_posts_one_item_per_symbol(
    call: Callable[..., Any],
    operation: str,
    http: HttpMock,
    logged_in: None,
    stock_api: None,
):
    http.get(
        f"{API}/midlands/lists/default/",
        json={
            "results": [
                {"display_name": "Other", "id": "LIST0"},
                {"display_name": "Tech", "id": "LIST1"},
            ]
        },
    )
    http.post(f"{API}/midlands/lists/items/", json={"ok": True})

    result = call(["aapl", " AAPL "], name="Tech")

    assert result == [{"ok": True}]
    assert posts(http) == [
        (
            "POST",
            f"{API}/midlands/lists/items/",
            {
                "LIST1": [
                    {
                        "object_type": "instrument",
                        "object_id": INSTRUMENT_ID,
                        "operation": operation,
                    }
                ]
            },
        )
    ]


# A failed request raises these exceptions today; #6 changes how a failed request reports.


def test_download_document_raises_attribute_error_when_the_download_fails(
    http: HttpMock, logged_in: None, tmp_path: Path
):
    url = f"{API}/documents/DOC1/download/"
    http.get(url, status=500)

    with pytest.raises(AttributeError):
        documents.download_document(url, name="statement", dirpath=f"{tmp_path}/")


@pytest.mark.parametrize(
    "call",
    [
        lambda: documents.get_watchlist_by_name("Tech"),
        lambda: documents.post_symbols_to_watchlist(SYMBOL, name="Tech"),
        lambda: documents.delete_symbols_from_watchlist(SYMBOL, name="Tech"),
    ],
    ids=["get_watchlist_by_name", "post_symbols_to_watchlist", "delete_symbols_from_watchlist"],
)
def test_watchlist_functions_raise_type_error_when_the_watchlists_request_fails(
    call: Callable[[], Any], http: HttpMock, logged_in: None, stock_api: None
):
    http.get(f"{API}/midlands/lists/default/", status=500)

    with pytest.raises(TypeError):
        call()
