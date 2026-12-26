"""An order names its account by the listing's URL only when that URL names the account's number.

``order_account`` is the check; the stock and option placements reach it after the listing
read and before any later request. The account numbers here are made up.
"""

import re
from typing import Any

import pytest

from greenrobin_stocks import Client, UnreadableFieldError
from greenrobin_stocks._accounts._selection.models import Account
from greenrobin_stocks._accounts._selection.rules import OrderAccount, order_account
from greenrobin_stocks._models.base import build
from tests.accounts.selection.support import renumbered
from tests.conftest import HttpMock, posts
from tests.option_orders.placement import support as option
from tests.stock_orders.placement import support as stock
from tests.support import ANSWER_CLAUSE, LETTERED_QR1

pytestmark = pytest.mark.unit

NUMBER = LETTERED_QR1
ACCOUNTS = "https://api.robinhood.com/accounts/"
OWN_URL = f"{ACCOUNTS}{NUMBER}/"
URL_MESSAGE = f"Account.url: expected the URL of the account's own number; {ANSWER_CLAUSE}"

# URLs that name the account's own number: exactly, in other letter case, with a query.
ACCEPTED = {
    "exact": OWN_URL,
    "other-case": f"{ACCOUNTS}{NUMBER.lower()}/",
    "query": f"{OWN_URL}?x=1",
}
# URLs that don't: another number, an unparsable URL, another path, a percent-encoded segment.
REFUSED = {
    "another-number": f"{ACCOUNTS}5QR00002/",
    "unparsable": "http://[bad",
    "another-path": f"https://api.robinhood.com/positions/{NUMBER}/",
    "percent-encoded": f"{ACCOUNTS}5QR0000%31/",
}
# The refusals the placements are proven on, and the edges they still send.
PLACEMENT_REFUSED = {name: REFUSED[name] for name in ("another-number", "unparsable")}
PLACEMENT_ACCEPTED = {name: ACCEPTED[name] for name in ("other-case", "query")}

STOCK_METHOD = stock.CALLS[0][0]
OPTION_METHOD = "order_buy_option_market_by_id"


def account(url: str | None) -> Account:
    return build(Account, {"account_number": NUMBER, "url": url})


def listed_with(entries: list[dict[str, Any]], url: str) -> list[dict[str, Any]]:
    """``entries`` with the marked default, listed first, renumbered ``NUMBER`` and given ``url``."""
    first, *rest = entries
    return [{**renumbered(first, NUMBER), "url": url}, *rest]


def assert_names_no_value(error: UnreadableFieldError, url: str) -> None:
    message = str(error)
    assert message == URL_MESSAGE
    assert NUMBER not in message
    assert NUMBER.lower() not in message
    assert url not in message


# order_account


@pytest.mark.parametrize("url", ACCEPTED.values(), ids=ACCEPTED.keys())
def test_a_url_naming_the_accounts_own_number_is_kept_as_listed(url: str):
    record = account(url)

    checked = order_account(record)

    assert checked == OrderAccount(account=record, number=NUMBER, url=url)


@pytest.mark.parametrize("url", REFUSED.values(), ids=REFUSED.keys())
def test_a_url_not_naming_the_accounts_number_raises_naming_the_field_alone(url: str):
    with pytest.raises(UnreadableFieldError) as raised:
        order_account(account(url))

    assert_names_no_value(raised.value, url)
    assert raised.value.__cause__ is None


def test_an_account_with_no_url_keeps_its_own_message():
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^Account\.url: expected a string; {re.escape(ANSWER_CLAUSE)}$",
    ):
        order_account(account(None))


# Through the clients: a stock order


@pytest.mark.parametrize("url", PLACEMENT_REFUSED.values(), ids=PLACEMENT_REFUSED.keys())
def test_a_stock_order_is_refused_after_the_listing_read_alone(
    client: Client, http: HttpMock, url: str
):
    stock.answer_placement(http, listed_with(stock.entries(), url))

    with pytest.raises(UnreadableFieldError, match=r"^Account\.url") as raised:
        getattr(client, STOCK_METHOD)(*stock.CALLS[0][1])

    assert_names_no_value(raised.value, url)
    assert stock.requests(http) == [stock.LISTING_REQUEST]
    assert posts(http) == []


@pytest.mark.parametrize("url", PLACEMENT_ACCEPTED.values(), ids=PLACEMENT_ACCEPTED.keys())
def test_a_stock_order_names_the_url_as_listed(client: Client, http: HttpMock, url: str):
    stock.answer_placement(http, listed_with(stock.entries(), url))

    getattr(client, STOCK_METHOD)(*stock.CALLS[0][1])

    [(_, _, body)] = posts(http)
    assert body["account"] == url


# Through the clients: an option order, which reads its option before the account


@pytest.mark.parametrize("url", PLACEMENT_REFUSED.values(), ids=PLACEMENT_REFUSED.keys())
def test_an_option_order_is_refused_after_the_listing_read(
    client: Client, http: HttpMock, url: str
):
    option.answer_placement(http, OPTION_METHOD, listed_with(option.entries(), url))

    with pytest.raises(UnreadableFieldError, match=r"^Account\.url") as raised:
        option.call(client, OPTION_METHOD)

    assert_names_no_value(raised.value, url)
    assert option.requests(http) == [*option.lookup_requests(OPTION_METHOD), option.LISTING]
    assert posts(http) == []


@pytest.mark.parametrize("url", PLACEMENT_ACCEPTED.values(), ids=PLACEMENT_ACCEPTED.keys())
def test_an_option_order_names_the_url_as_listed(client: Client, http: HttpMock, url: str):
    option.answer_placement(http, OPTION_METHOD, listed_with(option.entries(), url))

    option.call(client, OPTION_METHOD)

    [(_, _, body)] = posts(http)
    assert body["account"] == url
