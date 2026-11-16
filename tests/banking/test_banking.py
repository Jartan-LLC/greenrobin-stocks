"""What each banking function sends, and what it makes of the reply, as they are today."""

from collections.abc import Callable
from typing import Any

import pytest
import responses

import greenrobin_stocks as rh
from tests.conftest import API, UUID, posts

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
    call: Callable[..., Any], direction: str, http: responses.RequestsMock, logged_in: None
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
