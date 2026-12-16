"""The list search keeps only the active options of the chain it searched, logged in or not.

``find_tradable_options`` and the four ``find_options_by_*`` finders share one search. A result
Robinhood answers that isn't ``active``, or that belongs to another chain than the one searched,
is dropped as a result of another expiration date, strike or type is, and a finder asks no
market data for it. Every case runs on ``Client`` and ``AsyncClient`` through the harness.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, QuotedOption
from tests.conftest import HttpMock
from tests.options.index import payloads
from tests.options.lookups import fixtures as lookups
from tests.options.quotes import fixtures as quotes

pytestmark = pytest.mark.unit


def inactive(record: dict[str, Any]) -> None:
    record["state"] = "inactive"


def stateless(record: dict[str, Any]) -> None:
    del record["state"]


def of_another_chain(record: dict[str, Any]) -> None:
    record["chain_id"] = lookups.OTHER_CHAIN_ID


def chainless(record: dict[str, Any]) -> None:
    del record["chain_id"]


# Each change that makes a result something the search didn't ask for.
DROPPED: dict[str, Callable[[dict[str, Any]], None]] = {
    "inactive": inactive,
    "stateless": stateless,
    "other-chain": of_another_chain,
    "chainless": chainless,
}


def changed(record: dict[str, Any], change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    change(record)
    return record


# find_tradable_options


@pytest.mark.parametrize("change", DROPPED.values(), ids=DROPPED.keys())
def test_a_result_the_search_did_not_ask_for_is_dropped(
    client: Client, http: HttpMock, change: Callable[[dict[str, Any]], None]
):
    lookups.answer_instrument(http)
    dropped = changed(lookups.other_option(), change)
    http.get(lookups.OPTION_INSTRUMENTS, json=lookups.page(dropped, lookups.option()))

    found = client.find_tradable_options("AAPL")

    assert [o.id for o in found] == [lookups.OPTION_ID]


def test_every_result_the_search_did_not_ask_for_is_dropped_from_one_page(
    client: Client, http: HttpMock
):
    lookups.answer_instrument(http)
    dropped = [changed(lookups.other_option(), change) for change in DROPPED.values()]
    http.get(lookups.OPTION_INSTRUMENTS, json=lookups.page(lookups.option(), *dropped))

    found = client.find_tradable_options("AAPL")

    assert [o.id for o in found] == [lookups.OPTION_ID]


def test_a_result_whose_chain_id_differs_only_in_case_is_kept(client: Client, http: HttpMock):
    lookups.answer_instrument(http)
    upper = lookups.other_option(chain_id=lookups.CHAIN_ID.upper())
    http.get(lookups.OPTION_INSTRUMENTS, json=lookups.page(lookups.option(), upper))

    found = client.find_tradable_options("AAPL")

    assert [o.id for o in found] == [lookups.OPTION_ID, lookups.OTHER_OPTION_ID]


def test_an_index_record_answered_on_two_chains_comes_back_once_under_its_own(
    client: Client, http: HttpMock
):
    on_a = payloads.option_record(payloads.CHAIN_A, "SPX", "A1")
    payloads.answer_chains(http, "SPX", [(payloads.CHAIN_A, "SPX"), (payloads.CHAIN_B, "SPXW")])
    payloads.answer_search(http, payloads.CHAIN_A, "SPX", on_a)
    payloads.answer_search(http, payloads.CHAIN_B, "SPXW", on_a)

    found = client.find_tradable_options("SPX")

    assert [(o.id, o.chain_id) for o in found] == [(on_a["id"], payloads.CHAIN_A)]
    assert payloads.sent(http)[-2:] == [
        payloads.search_request(payloads.CHAIN_A, "SPX"),
        payloads.search_request(payloads.CHAIN_B, "SPXW"),
    ]


# The finders

DATE = {"expiration_dates": "2026-01-02"}
STRIKE = {"strike_price": "122.5555"}
# Each finder's call after the ticker, and the filters its search sends.
FINDERS: dict[str, tuple[tuple[Any, ...], dict[str, Any], dict[str, str]]] = {
    "find_options_by_expiration": (("2026-01-02",), {}, DATE),
    "find_options_by_strike": (("122.5555",), {}, STRIKE),
    "find_options_by_expiration_and_strike": (("2026-01-02", "122.5555"), {}, DATE | STRIKE),
    "find_options_by_specific_profitability": ((), {"expiration_date": "2026-01-02"}, DATE),
}


def find(client: Client, name: str) -> list[Any]:
    args, kwargs, _ = FINDERS[name]
    return getattr(client, name)("AAPL", *args, **kwargs)


def quoted_ids(results: list[Any]) -> list[str | None]:
    assert all(isinstance(result, QuotedOption) for result in results)
    return [result.option.id for result in results]


@pytest.mark.parametrize("name", FINDERS)
@pytest.mark.parametrize("change", DROPPED.values(), ids=DROPPED.keys())
def test_a_finder_drops_the_result_and_asks_no_market_data_for_it(
    client: Client, http: HttpMock, change: Callable[[dict[str, Any]], None], name: str
):
    kept = quotes.option(0)
    dropped = changed(quotes.option(1), change)
    quotes.answer_instrument(http)
    quotes.answer_search(http, quotes.page(kept, dropped), **FINDERS[name][2])
    quotes.answer_market_data(http, [kept["id"]])
    # Answered too, so a search that kept the result fails the assertions, not the mock.
    quotes.answer_market_data(http, [kept["id"], dropped["id"]])

    results = find(client, name)

    assert quoted_ids(results) == [kept["id"]]
    assert quotes.market_data_requests(http) == [[quotes.instrument_url(kept["id"])]]


@pytest.mark.parametrize("name", FINDERS)
def test_a_finder_keeps_a_result_whose_chain_id_differs_only_in_case(
    client: Client, http: HttpMock, name: str
):
    first = quotes.option(0)
    upper = quotes.option(1, chain_id=quotes.CHAIN_ID.upper())
    quotes.answer_instrument(http)
    quotes.answer_search(http, quotes.page(first, upper), **FINDERS[name][2])
    quotes.answer_market_data(http, [first["id"], upper["id"]])

    results = find(client, name)

    assert quoted_ids(results) == [first["id"], upper["id"]]


# No login


def test_a_logged_out_client_searches_and_gets_the_options(
    logged_out_client: Client, http: HttpMock
):
    lookups.answer_instrument(http, json=lookups.load("find_tradable_options"))
    http.get(lookups.OPTION_INSTRUMENTS, json=lookups.search_page())

    found = logged_out_client.find_tradable_options("AAPL")

    assert [o.id for o in found] == [lookups.SEARCH_OPTION_ID]
    assert lookups.sent(http) == [
        lookups.INSTRUMENT_REQUEST,
        ("GET", lookups.OPTION_INSTRUMENTS, lookups.SEARCH_QUERY),
    ]
