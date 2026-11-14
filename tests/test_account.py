"""The POST each account function sends: method, URL and body, as they are today."""

import pytest
import responses

import greenrobin_stocks as rh
from tests.conftest import API, INSTRUMENT_ID, UUID, posts

pytestmark = pytest.mark.unit

RELATIONSHIP_URL = f"{API}/ach/relationships/REL1/"
TRANSFER_REPLY = {"id": "TRANSFER1", "state": "pending"}


@pytest.mark.parametrize(
    ("call", "direction"),
    [
        (rh.withdrawl_funds_to_bank_account, "withdraw"),
        (rh.deposit_funds_to_robinhood_account, "deposit"),
    ],
    ids=["withdrawl_funds_to_bank_account", "deposit_funds_to_robinhood_account"],
)
def test_transfer_posts_a_form_body(
    call, direction: str, http: responses.RequestsMock, logged_in: None
):
    http.post(f"{API}/ach/transfers/", json=TRANSFER_REPLY)

    result = call(RELATIONSHIP_URL, 100)

    assert result == TRANSFER_REPLY
    [(method, url, body)] = posts(http)
    assert (method, url) == ("POST", f"{API}/ach/transfers/")
    assert UUID.match(body.pop("ref_id"))
    assert body == {"amount": "100", "direction": direction, "ach_relationship": RELATIONSHIP_URL}


def test_transfer_filters_the_reply_by_info(http: responses.RequestsMock, logged_in: None):
    http.post(f"{API}/ach/transfers/", json=TRANSFER_REPLY)

    assert rh.deposit_funds_to_robinhood_account(RELATIONSHIP_URL, 100, info="state") == "pending"


def test_unlink_bank_account_posts_an_empty_body(http: responses.RequestsMock, logged_in: None):
    url = f"{API}/ach/relationships/REL1/unlink/"
    http.post(url, json={})

    result = rh.unlink_bank_account("REL1")

    assert result == {}
    assert posts(http) == [("POST", url, None)]


@pytest.mark.parametrize(
    ("call", "operation"),
    [
        (rh.post_symbols_to_watchlist, "create"),
        (rh.delete_symbols_from_watchlist, "delete"),
    ],
    ids=["post_symbols_to_watchlist", "delete_symbols_from_watchlist"],
)
def test_watchlist_change_posts_one_item_per_symbol(
    call, operation: str, http: responses.RequestsMock, logged_in: None, stock_api: None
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
