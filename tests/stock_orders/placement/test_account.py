"""The account each order goes to, on the selection's operations.

The listing is the copied one with its marked default listed last, so a placement that took
the first account listed would send the wrong account's URL.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, DefaultAccountError, RequestRefusedError
from greenrobin_stocks._accounts._selection.operations import ACCOUNTS_URL
from tests.conftest import HttpMock, posts
from tests.stock_orders.placement.support import (
    CALLS,
    DEFAULT_URL,
    LISTING_REQUEST,
    PLACEMENT_REQUESTS,
    POST_REQUEST,
    SECOND,
    SECOND_URL,
    Call,
    account_request,
    answer_listing,
    answer_placement,
    call_ids,
    instrument_request,
    marked,
    posted,
    quote_request,
    requests,
)

pytestmark = pytest.mark.unit

ALL_CALLS = pytest.mark.parametrize("call", CALLS, ids=call_ids)


def place(client: Client, call: Call, **keywords: Any) -> object:
    name, arguments, defaults = call
    return getattr(client, name)(*arguments, **defaults, **keywords)


@ALL_CALLS
def test_with_no_number_the_order_goes_to_the_marked_default_listed_last(
    client: Client, http: HttpMock, call: Call
):
    answer_placement(http)

    place(client, call)

    assert posted(http)["account"] == DEFAULT_URL
    assert requests(http) == PLACEMENT_REQUESTS


@ALL_CALLS
def test_with_a_number_the_order_goes_to_that_account_with_no_listing(
    client: Client, http: HttpMock, call: Call
):
    answer_placement(http, account=SECOND)

    place(client, call, account_number=SECOND)

    assert posted(http)["account"] == SECOND_URL
    assert requests(http) == [
        account_request(SECOND),
        instrument_request(),
        quote_request(),
        POST_REQUEST,
    ]


@ALL_CALLS
@pytest.mark.parametrize(
    "markers", [(False, False, False), (True, True, False)], ids=["none", "two"]
)
def test_no_single_marked_default_raises_after_the_listing_alone(
    client: Client, http: HttpMock, call: Call, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        place(client, call)

    assert requests(http) == [LISTING_REQUEST]
    assert posts(http) == []


@ALL_CALLS
def test_an_account_robinhood_answers_404_for_raises_with_the_status_and_no_post(
    client: Client, http: HttpMock, call: Call
):
    http.get(f"{ACCOUNTS_URL}{SECOND}/", status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        place(client, call, account_number=SECOND)

    assert raised.value.status == 404
    assert requests(http) == [account_request(SECOND)]
    assert posts(http) == []


@ALL_CALLS
@pytest.mark.parametrize(
    ("number", "error"),
    [("", ValueError), ("../orders", ValueError), (12345, TypeError)],
    ids=["empty", "path", "int"],
)
def test_a_malformed_number_is_refused_naming_it_without_the_value_and_sends_nothing(
    client: Client, http: HttpMock, call: Call, number: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number") as raised:
        place(client, call, account_number=number)

    assert "../orders" not in str(raised.value)
    assert "12345" not in str(raised.value)
    assert http.calls == []
