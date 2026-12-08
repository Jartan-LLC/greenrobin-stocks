"""The exact requests of every branch, sub-$1 prices, on both clients.

Each case serves the real option lookup and account selection from the copied fixtures, the
default account listed last, and asserts the whole request list by equality: the lookup's reads,
the listing, one POST. The expected bodies are written out below in full; ``ref_id`` is checked
as a UUID4 and then compared away.
"""

import uuid
from typing import Any

import pytest

from greenrobin_stocks import Client, OptionOrder
from tests.accounts.selection.support import renumbered
from tests.conftest import HttpMock
from tests.option_orders.placement.support import (
    ACCOUNT_URLS,
    ACCOUNTS_URL,
    CONTRACT_METHODS,
    DEFAULT,
    ID_METHODS,
    LISTING,
    MARKET_METHODS,
    METHODS,
    OPTION_INSTRUMENTS,
    OPTION_URL,
    SECOND,
    Sent,
    answer_listing,
    answer_lookup,
    answer_placement,
    answer_post,
    call,
    contract_twin,
    entries,
    lookup_requests,
    order_answer,
    order_post,
    place,
    requests,
)

pytestmark = pytest.mark.unit


def body(side: str, position_effect: str, direction: str, **fields: str) -> dict[str, Any]:
    """The order body with the leg's side, effect and direction, ``fields`` replacing or adding."""
    return {
        "account": ACCOUNT_URLS[0],
        "direction": direction,
        "time_in_force": "gfd",
        "legs": [
            {
                "position_effect": position_effect,
                "side": side,
                "ratio_quantity": 1,
                "option": OPTION_URL,
            }
        ],
        "type": "limit",
        "trigger": "immediate",
        "quantity": "2",
        "override_day_trade_checks": False,
        "override_dtbp_checks": False,
        **fields,
    }


MARKET = {"type": "market", "quantity": "1"}
MARKET_SELL = body("sell", "close", "credit", **MARKET)
MARKET_BUY = body("buy", "open", "debit", **MARKET)

# Each contract method's body without ref_id, for the call of support.CALLS.
BODIES: dict[str, dict[str, Any]] = {
    "order_buy_option_limit": body("buy", "open", "debit", price="0.35"),
    "order_sell_option_limit": body("sell", "close", "credit", price="0.35"),
    "order_buy_option_stop_limit": body(
        "buy", "open", "debit", trigger="stop", price="0.40", stop_price="0.35"
    ),
    "order_sell_option_stop_limit": body(
        "sell", "close", "credit", trigger="stop", price="0.30", stop_price="0.35"
    ),
    "order_buy_option_market": MARKET_BUY,
    "order_sell_option_market": MARKET_SELL,
}


def sent_body(sent: Sent) -> dict[str, Any]:
    """The POST's body with its ``ref_id``, after checking it a UUID4, taken out."""
    found: dict[str, Any] = dict(sent[3])
    ref_id = found.pop("ref_id")
    assert uuid.UUID(ref_id).version == 4
    assert str(uuid.UUID(ref_id)) == ref_id
    return found


def expected_requests(name: str, posted: Sent) -> list[Sent]:
    return [*lookup_requests(name), LISTING, posted]


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_each_contract_branch_sends_the_lookup_the_listing_and_one_exact_post(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http, name)

    order = call(client, name)

    sent = requests(http)
    assert sent == expected_requests(name, order_post(sent[-1][3]))
    assert sent_body(sent[-1]) == BODIES[name]
    assert isinstance(order, OptionOrder)
    assert order.raw == order_answer()


@pytest.mark.parametrize("name", ID_METHODS)
def test_each_by_id_branch_reads_the_option_by_id_only_and_sends_its_twins_body(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http, name)

    order = call(client, name)

    sent = requests(http)
    assert sent == expected_requests(name, order_post(sent[-1][3]))
    assert sent_body(sent[-1]) == BODIES[contract_twin(name)]
    assert isinstance(order, OptionOrder)
    assert order.raw == order_answer()


@pytest.mark.parametrize("name", MARKET_METHODS)
def test_a_market_order_sends_no_price_and_no_quote_request(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http, name)

    call(client, name)

    sent = requests(http)
    assert {"price", "stop_price"} & set(sent[-1][3]) == set()
    assert (sent[-1][3]["type"], sent[-1][3]["trigger"]) == ("market", "immediate")
    assert [s for s in sent if "quote" in s[1] or "marketdata" in s[1]] == []


# The default account is the marked one wherever it is listed


@pytest.mark.parametrize("name", METHODS)
def test_the_default_listed_first_is_the_account_sent(client: Client, http: HttpMock, name: str):
    answer_placement(http, name, entries())

    call(client, name)

    assert requests(http)[-1][3]["account"] == ACCOUNT_URLS[0]
    assert ACCOUNT_URLS[0].endswith(f"/{DEFAULT}/")


@pytest.mark.parametrize("name", METHODS)
def test_a_given_account_is_matched_on_the_listing_and_sent_in_the_query_and_the_body(
    client: Client, http: HttpMock, name: str
):
    answer_lookup(http, name)
    answer_listing(http, entries())
    answer_post(http, SECOND)

    place(client, name, account_number=SECOND)

    sent = requests(http)
    assert sent == [*lookup_requests(name), LISTING, order_post(sent[-1][3], SECOND)]
    assert sent_body(sent[-1])["account"] == ACCOUNT_URLS[1]


@pytest.mark.parametrize("name", METHODS)
def test_a_given_number_in_another_letter_case_is_sent_in_the_listings_spelling(
    client: Client, http: HttpMock, name: str
):
    first, second, third = entries()
    answer_lookup(http, name)
    answer_listing(http, [first, renumbered(second, "5QR00002"), third])
    answer_post(http, "5QR00002")

    place(client, name, account_number="5qr00002")

    sent = requests(http)
    assert sent[-1][2] == {"account_numbers": "5QR00002"}
    assert sent_body(sent[-1])["account"] == f"{ACCOUNTS_URL}5QR00002/"


@pytest.mark.parametrize("name", METHODS)
def test_two_calls_bodies_differ_only_in_ref_id(client: Client, http: HttpMock, name: str):
    answer_placement(http, name)

    call(client, name)
    call(client, name)

    first, second = (s[3] for s in requests(http) if s[0] == "POST")
    assert first["ref_id"] != second["ref_id"]
    assert {**first, "ref_id": None} == {**second, "ref_id": None}


# time_in_force: good-for-day by default, else sent as given


@pytest.mark.parametrize("name", METHODS)
def test_no_time_in_force_sends_good_for_day(client: Client, http: HttpMock, name: str):
    answer_placement(http, name)

    call(client, name)

    assert requests(http)[-1][3]["time_in_force"] == "gfd"


@pytest.mark.parametrize(
    ("name", "time_in_force"),
    [
        *[
            (name, tif)
            for name in METHODS
            if name not in MARKET_METHODS
            for tif in ("gtc", "gfd", "ioc", "opg")
        ],
        *[(name, tif) for name in MARKET_METHODS for tif in ("gfd", "ioc", "opg")],
    ],
)
def test_time_in_force_is_sent_as_given(
    client: Client, http: HttpMock, name: str, time_in_force: str
):
    answer_placement(http, name)

    place(client, name, time_in_force=time_in_force)

    assert requests(http)[-1][3]["time_in_force"] == time_in_force


# The caller's digits, never reformatted


@pytest.mark.parametrize("name", ["order_buy_option_limit", "order_sell_option_limit_by_id"])
def test_a_price_with_a_trailing_zero_is_sent_with_its_digits(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http, name)

    place(client, name, price="0.350")

    assert requests(http)[-1][3]["price"] == "0.350"


@pytest.mark.parametrize(
    ("given", "sent"),
    [(2, "2"), ("2", "2"), ("2.0", "2.0")],
)
def test_a_whole_quantity_is_sent_as_given(
    client: Client, http: HttpMock, given: object, sent: str
):
    answer_placement(http, "order_buy_option_limit")

    place(client, "order_buy_option_limit", quantity=given)

    assert requests(http)[-1][3]["quantity"] == sent


# No leg is the bare list URL or None


@pytest.mark.parametrize("name", METHODS)
def test_no_request_carries_the_bare_instruments_url_or_none_as_a_leg(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http, name)

    call(client, name)

    sent = requests(http)
    assert all(not (s[0] == "GET" and s[1] == OPTION_INSTRUMENTS and s[2] == {}) for s in sent)
    assert [leg["option"] for leg in sent[-1][3]["legs"]] == [OPTION_URL]
