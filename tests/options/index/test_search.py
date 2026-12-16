"""The tradable-option search on an index: one search per listed chain.

Every client case runs on ``Client`` and ``AsyncClient`` through the harness.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    OptionInstrument,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._options import tradable_options
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.options.index.payloads import (
    CHAIN_A,
    CHAIN_B,
    OPTION_INSTRUMENTS,
    answer_chains,
    answer_search,
    chain_request,
    index_request,
    option_record,
    page,
    search_query,
    search_request,
    sent,
)

pytestmark = pytest.mark.unit

TWO_CHAIN_SPX = [(CHAIN_A, "SPX"), (CHAIN_B, "SPXW")]
RESOLVE_REQUESTS = [index_request("SPX"), chain_request(CHAIN_A), chain_request(CHAIN_B)]
PAGE_2 = f"{OPTION_INSTRUMENTS}?cursor=b2"


def two_chain_options() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    on_a = [option_record(CHAIN_A, "SPX", "A1"), option_record(CHAIN_A, "SPX", "A2")]
    on_b = [option_record(CHAIN_B, "SPXW", "B1")]
    return on_a, on_b


def test_every_listed_chains_options_come_back_in_listed_order(client: Client, http: HttpMock):
    on_a, on_b = two_chain_options()
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX", *on_a)
    answer_search(http, CHAIN_B, "SPXW", *on_b)

    found = client.find_tradable_options("SPX")

    assert all(isinstance(option, OptionInstrument) for option in found)
    assert [(o.id, o.chain_id, o.chain_symbol) for o in found] == [
        (o["id"], o["chain_id"], o["chain_symbol"]) for o in on_a + on_b
    ]
    assert sent(http) == [
        *RESOLVE_REQUESTS,
        search_request(CHAIN_A, "SPX"),
        search_request(CHAIN_B, "SPXW"),
    ]


def test_the_operation_sends_the_same_requests(logged_out_client: Client, http: HttpMock):
    on_a, on_b = two_chain_options()
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX", *on_a)
    answer_search(http, CHAIN_B, "SPXW", *on_b)

    found = run_routine(logged_out_client, tradable_options(logged_out_client._state, "SPX"))

    assert [option.id for option in found] == [o["id"] for o in on_a + on_b]
    assert len(sent(http)) == 5


def test_the_filters_go_on_every_chains_search(client: Client, http: HttpMock):
    filters = {"expiration_dates": "2026-01-02", "strike_price": "6000", "type": "put"}
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX", **filters)
    answer_search(http, CHAIN_B, "SPXW", **filters)

    # "Put" is off the annotation on purpose: the run time case-folds the option type.
    client.find_tradable_options(
        "SPX",
        expiration_date="2026-01-02",
        strike_price="6000",
        option_type="Put",  # pyright: ignore[reportArgumentType]
    )

    assert sent(http)[3:] == [
        search_request(CHAIN_A, "SPX", **filters),
        search_request(CHAIN_B, "SPXW", **filters),
    ]


def test_a_filter_left_none_is_not_sent(client: Client, http: HttpMock):
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX", type="call")
    answer_search(http, CHAIN_B, "SPXW", type="call")

    client.find_tradable_options("SPX", expiration_date=None, option_type="call")

    assert sent(http)[3:] == [
        search_request(CHAIN_A, "SPX", type="call"),
        search_request(CHAIN_B, "SPXW", type="call"),
    ]


def test_searches_matching_nothing_give_an_empty_list(client: Client, http: HttpMock):
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX")
    answer_search(http, CHAIN_B, "SPXW")

    assert client.find_tradable_options("SPX") == []


def test_one_empty_chain_leaves_the_others_options(client: Client, http: HttpMock):
    _, on_b = two_chain_options()
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX")
    answer_search(http, CHAIN_B, "SPXW", *on_b)

    assert [option.id for option in client.find_tradable_options("SPX")] == [on_b[0]["id"]]


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"json": {"next": None}}, UnexpectedResponseError),
    ],
    ids=["500", "no-results"],
)
def test_a_later_page_failing_raises_with_no_list(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    on_a, on_b = two_chain_options()
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX", *on_a)
    http.get(OPTION_INSTRUMENTS, query=search_query(CHAIN_B, "SPXW"), json=page(*on_b, link=PAGE_2))
    http.get(PAGE_2, **reply)

    with pytest.raises(error) as raised:
        client.find_tradable_options("SPX")

    assert type(raised.value) is error
    assert sent(http)[-1] == ("GET", OPTION_INSTRUMENTS, {"cursor": "b2"})


# The search's input refusals, before the record read


# The method's lead on each refusal, before the argument named.
METHOD_LEAD = r"^find_tradable_options\(\): "


@pytest.mark.parametrize(
    ("filters", "error", "pattern"),
    [
        ({"strike_price": 122.5}, TypeError, METHOD_LEAD + r"strike_price"),
        ({"strike_price": True}, TypeError, METHOD_LEAD + r"strike_price"),
        ({"strike_price": "abc"}, ValueError, METHOD_LEAD + r"strike_price"),
        ({"option_type": "both"}, ValueError, METHOD_LEAD + r"option_type"),
        ({"expiration_date": "2026-1-2"}, ValueError, METHOD_LEAD + r"expiration_date"),
    ],
    ids=["float", "bool", "abc", "both", "short-date"],
)
def test_a_refused_input_sends_nothing(
    client: Client, http: HttpMock, filters: dict[str, Any], error: type[Exception], pattern: str
):
    with pytest.raises(error, match=pattern):
        client.find_tradable_options("SPX", **filters)
    assert http.calls == []
