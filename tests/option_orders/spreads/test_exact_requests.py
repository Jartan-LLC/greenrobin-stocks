"""The exact requests of each method branch and leg form, on both clients through the harness.

The whole request list is asserted by equality, never a prefix; each POST body is compared
whole after its ``ref_id`` is checked as a UUID4 and set apart.
"""

import re
import uuid
from typing import Any

import pytest

from greenrobin_stocks import Client, OptionOrder
from tests.accounts.selection.support import renumbered
from tests.conftest import HttpMock, posts
from tests.option_orders.spreads.support import (
    ACCOUNT_URLS,
    ACCOUNTS_URL,
    CHAIN_READS,
    CONTRACT_LOOKUPS,
    INSTRUMENT_READ,
    LISTING,
    METHODS,
    OPTION_ID,
    OPTION_INSTRUMENTS,
    OPTION_URL,
    SECOND,
    SECOND_ID,
    SECOND_URL,
    STRIKE,
    Call,
    Sent,
    answer_by_id,
    answer_contract_lookups,
    answer_instrument,
    answer_listing,
    answer_post,
    answer_spread,
    by_id_read,
    contract_legs,
    entries,
    expected_body,
    id_legs,
    mixed_legs,
    order_answer,
    order_post,
    requests,
    search,
)

pytestmark = pytest.mark.unit

CREDIT_SPREAD: Call = ("order_option_spread", ("aapl", 2, "credit", "0.35"), {})


def set_apart(sent: list[Sent]) -> tuple[list[Sent], str]:
    """``sent`` with the last request's ``ref_id`` removed, checked as a UUID4, and that id."""
    method, url, query, body = sent[-1]
    rest: dict[str, Any] = dict(body)
    ref_id = rest.pop("ref_id")
    assert uuid.UUID(ref_id).version == 4
    assert str(uuid.UUID(ref_id)) == ref_id
    return [*sent[:-1], (method, url, query, rest)], ref_id


def spread(client: Client, **keywords: Any) -> OptionOrder:
    """The base spread's call, ``keywords`` replacing its keywords."""
    values: dict[str, Any] = {"spread": contract_legs(), **keywords}
    return client.order_option_spread("aapl", 2, "debit", "0.35", **values)


def test_a_spread_sends_each_legs_lookup_the_listing_and_one_post(client: Client, http: HttpMock):
    answer_spread(http)

    result = spread(client)

    sent, _ = set_apart(requests(http))
    assert sent == [*CONTRACT_LOOKUPS, *CHAIN_READS, LISTING, order_post(expected_body())]
    assert isinstance(result, OptionOrder)
    assert result.raw == order_answer()


def test_a_given_account_number_is_matched_on_the_listing_and_sent_in_the_query(
    client: Client, http: HttpMock
):
    answer_spread(http, SECOND)

    spread(client, account_number=SECOND)

    sent, _ = set_apart(requests(http))
    assert sent == [
        *CONTRACT_LOOKUPS,
        *CHAIN_READS,
        LISTING,
        order_post(expected_body(account=ACCOUNT_URLS[1]), SECOND),
    ]


def test_a_given_number_in_another_letter_case_is_sent_in_the_listings_spelling(
    client: Client, http: HttpMock
):
    first, second, third = entries()
    answer_contract_lookups(http)
    answer_listing(http, [first, renumbered(second, "5QR00002"), third])
    answer_post(http, "5QR00002")

    spread(client, account_number="5qr00002")

    sent, _ = set_apart(requests(http))
    assert sent == [
        *CONTRACT_LOOKUPS,
        *CHAIN_READS,
        LISTING,
        order_post(expected_body(account=f"{ACCOUNTS_URL}5QR00002/"), "5QR00002"),
    ]


def test_two_calls_differ_only_in_ref_id(client: Client, http: HttpMock):
    answer_spread(http)

    spread(client)
    spread(client)

    first, second = (body for _, _, body in posts(http))
    assert first["ref_id"] != second["ref_id"]
    assert {**first, "ref_id": None} == {**second, "ref_id": None}


@pytest.mark.parametrize(
    ("method", "direction"),
    [
        (CREDIT_SPREAD, "credit"),
        (METHODS[1], "credit"),
        (METHODS[2], "debit"),
    ],
    ids=["order_option_spread-credit", "order_option_credit_spread", "order_option_debit_spread"],
)
def test_each_other_branch_sends_its_direction(
    client: Client, http: HttpMock, method: Call, direction: str
):
    name, args, keywords = method
    answer_spread(http)

    getattr(client, name)(*args, spread=contract_legs(), **keywords)

    sent, _ = set_apart(requests(http))
    assert sent == [
        *CONTRACT_LOOKUPS,
        *CHAIN_READS,
        LISTING,
        order_post(expected_body(direction=direction)),
    ]


def test_a_ratio_quantity_of_two_is_sent_as_the_json_integer_two(client: Client, http: HttpMock):
    answer_spread(http)
    legs = contract_legs()
    legs[1]["ratio_quantity"] = "2"

    spread(client, spread=legs)

    _, _, body = posts(http)[0]
    assert body["legs"][1]["ratio_quantity"] == 2
    assert type(body["legs"][1]["ratio_quantity"]) is int
    body.pop("ref_id")
    assert body == expected_body(ratios=(1, 2))


@pytest.mark.parametrize("method", METHODS, ids=lambda m: m[0])
def test_no_time_in_force_sends_good_for_day(client: Client, http: HttpMock, method: Call):
    name, args, keywords = method
    answer_spread(http)

    getattr(client, name)(*args, spread=contract_legs(), **keywords)

    assert requests(http)[-1][3]["time_in_force"] == "gfd"


@pytest.mark.parametrize("time_in_force", ["gtc", "gfd", "ioc", "opg"])
def test_a_time_in_force_is_sent_as_given(client: Client, http: HttpMock, time_in_force: str):
    answer_spread(http)

    spread(client, time_in_force=time_in_force)

    sent, _ = set_apart(requests(http))
    assert sent[-1] == order_post(expected_body(time_in_force=time_in_force))


@pytest.mark.parametrize("method", METHODS, ids=lambda m: m[0])
def test_each_wrapper_returns_what_order_option_spread_returns(
    client: Client, http: HttpMock, method: Call
):
    name, args, keywords = method
    answer_spread(http)

    result = getattr(client, name)(*args, spread=contract_legs(), **keywords)

    assert isinstance(result, OptionOrder)
    assert result.raw == spread(client).raw


# Leg forms


def test_legs_by_id_send_the_two_by_id_reads_the_instrument_read_and_the_same_body(
    client: Client, http: HttpMock
):
    answer_by_id(http, OPTION_ID)
    answer_by_id(http, SECOND_ID)
    answer_instrument(http)
    answer_listing(http)
    answer_post(http)

    spread(client, spread=id_legs())

    sent, _ = set_apart(requests(http))
    assert sent == [
        by_id_read(OPTION_ID),
        by_id_read(SECOND_ID),
        INSTRUMENT_READ,
        *CHAIN_READS,
        LISTING,
        order_post(expected_body()),
    ]


def test_mixed_legs_send_a_contract_lookup_a_by_id_read_the_instrument_read_and_the_same_body(
    client: Client, http: HttpMock
):
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID)
    answer_listing(http)
    answer_post(http)

    spread(client, spread=mixed_legs())

    sent, _ = set_apart(requests(http))
    assert sent == [
        INSTRUMENT_READ,
        search(STRIKE),
        by_id_read(SECOND_ID),
        INSTRUMENT_READ,
        *CHAIN_READS,
        LISTING,
        order_post(expected_body()),
    ]


# A net price below 3.00 off the chain's multi-leg tick


@pytest.mark.parametrize("price", ["0.37", "0.370"])
def test_a_net_price_off_the_chains_multileg_tick_is_refused_after_the_chain_reads(
    client: Client, http: HttpMock, price: str
):
    answer_spread(http)

    refusal = f"price is {price}, not a multiple of the chain's multi-leg tick 0.05"
    with pytest.raises(ValueError, match=f"^{re.escape(refusal)}$"):
        client.order_option_credit_spread("aapl", 2, price, spread=contract_legs())

    assert requests(http) == [*CONTRACT_LOOKUPS, *CHAIN_READS]


def test_no_request_or_leg_is_the_bare_instruments_list_or_holds_none(
    client: Client, http: HttpMock
):
    answer_spread(http)
    answer_by_id(http, SECOND_ID)

    spread(client)
    spread(client, spread=mixed_legs())

    assert all("None" not in str(call.request.url) for call in http.calls)
    assert all(
        not (url == OPTION_INSTRUMENTS and query == {}) for _, url, query, _ in requests(http)
    )
    options = [leg["option"] for _, _, body in posts(http) for leg in body["legs"]]
    assert options == [OPTION_URL, SECOND_URL] * 2
