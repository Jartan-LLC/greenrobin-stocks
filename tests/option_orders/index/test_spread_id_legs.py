"""Index spread legs named by id: checked against the chains the index lists.

Through the spread methods on both clients, and the rule (``check_leg_underlyings``) run
directly through ``run_routine`` on both drivers: for one of the five index symbols, a leg by id
is accepted when its option's ``chain_id`` is among the index record's ``tradable_chain_ids``,
at the cost of one ``indexes/`` read sent only when an id leg exists; for every other symbol the
leg's ``chain_id`` must be the instrument's ``tradable_chain_id``, after one ``instruments/``
read and with no ``indexes/`` read. Those reads are the rule's own: a spread that passes it reads
the index record, or the instrument, again in its chain step, before the account read.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    InactiveOptionError,
    NoTradableChainError,
    RequestRefusedError,
    UnknownSymbolError,
)
from greenrobin_stocks._option_orders._placement import IdTarget
from greenrobin_stocks._option_orders._spreads.legs import SpreadLeg
from greenrobin_stocks._option_orders._spreads.underlying import check_leg_underlyings
from greenrobin_stocks._options import FoundOption
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.option_orders.index.payloads import (
    AAPL_CALL,
    AAPL_CHAIN,
    CHAINS,
    FOUND_0,
    INDEX_SYMBOLS,
    LEG_0,
    LISTING,
    SPX_CHAIN,
    SPX_SPREAD_CHAIN_READS,
    SPXW_CALL,
    SPXW_CALL_2,
    SPXW_CHAIN,
    Option,
    account_reads,
    answer_by_id,
    answer_chains,
    answer_index,
    answer_placement,
    answer_two_chains,
    by_id_read,
    by_id_record,
    contract_leg,
    exactly,
    id_leg,
    index_option,
    index_read,
    index_reads,
    order_post,
    order_posts,
    page,
    requests,
    spread_body,
    two_chain_lookup,
)
from tests.option_orders.spreads.support import (
    API,
    INSTRUMENT_READ,
    INSTRUMENTS,
    chain_record,
    found_option,
    instrument_page,
)

pytestmark = pytest.mark.unit

AAPL_CALL_2 = Option("AAPL call 210", AAPL_CHAIN, "AAPL", "210")
AAPL_CHAIN_URL = f"{API}/options/chains/{AAPL_CHAIN}/"


def answer_aapl_instrument(http: HttpMock) -> None:
    """Answer the AAPL instrument read with a record whose tradable chain is ``AAPL_CHAIN``."""
    instruments = instrument_page()
    instruments["results"][0]["tradable_chain_id"] = AAPL_CHAIN
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instruments)


def answer_aapl_chain(http: HttpMock) -> None:
    """Answer the read of ``AAPL_CHAIN``, the spread's chain step's second request."""
    http.get(AAPL_CHAIN_URL, query={}, json={**chain_record(), "id": AAPL_CHAIN})


def unlisted(index: int, chain_symbol: str, symbol: str) -> str:
    return f"spread[{index}] names an option of {chain_symbol!r}, which is not on a chain {symbol!r} lists"


# Through the spread methods


def test_two_spxw_id_legs_on_spx_are_accepted_after_the_id_legs_index_read(
    client: Client, http: HttpMock
):
    answer_by_id(http, SPXW_CALL)
    answer_by_id(http, SPXW_CALL_2)
    answer_chains(http, "SPX", [(SPX_CHAIN, "SPX"), (SPXW_CHAIN, "SPXW")])
    answer_placement(http)

    client.order_option_spread(
        "SPX", 2, "debit", "0.35", spread=[id_leg(SPXW_CALL), id_leg(SPXW_CALL_2, "sell")]
    )

    assert requests(http) == [
        by_id_read(SPXW_CALL),
        by_id_read(SPXW_CALL_2),
        index_read("SPX"),
        *SPX_SPREAD_CHAIN_READS,
        LISTING,
        order_post(spread_body([("buy", SPXW_CALL), ("sell", SPXW_CALL_2)])),
    ]


def test_a_contract_leg_then_an_id_leg_add_one_index_read(client: Client, http: HttpMock):
    answer_two_chains(http, LEG_0, in_spx=True, in_spxw=False)
    answer_by_id(http, SPXW_CALL_2)
    answer_placement(http)

    client.order_option_debit_spread(
        "SPX", 2, "0.35", spread=[contract_leg(LEG_0), id_leg(SPXW_CALL_2, "sell")]
    )

    assert requests(http) == [
        *two_chain_lookup(LEG_0),
        by_id_read(SPXW_CALL_2),
        index_read("SPX"),
        *SPX_SPREAD_CHAIN_READS,
        LISTING,
        order_post(spread_body([("buy", FOUND_0), ("sell", SPXW_CALL_2)])),
    ]


@pytest.mark.parametrize("symbol", INDEX_SYMBOLS)
def test_an_id_leg_on_no_listed_chain_is_refused_before_the_account_read(
    client: Client, http: HttpMock, symbol: str
):
    own = index_option(symbol)
    answer_by_id(http, own)
    answer_by_id(http, AAPL_CALL)
    answer_index(http, symbol, [CHAINS[symbol]])

    with pytest.raises(ValueError, match=exactly(unlisted(1, "AAPL", symbol))):
        client.order_option_spread(
            symbol.lower(), 1, "credit", "0.35", spread=[id_leg(own), id_leg(AAPL_CALL, "sell")]
        )

    assert requests(http) == [by_id_read(own), by_id_read(AAPL_CALL), index_read(symbol)]
    assert account_reads(http) == []
    assert order_posts(http) == []


def test_an_aapl_spread_with_id_legs_sends_no_index_read(client: Client, http: HttpMock):
    answer_by_id(http, AAPL_CALL)
    answer_by_id(http, AAPL_CALL_2)
    answer_aapl_instrument(http)
    answer_aapl_chain(http)
    answer_placement(http)

    client.order_option_spread(
        "AAPL", 2, "debit", "0.35", spread=[id_leg(AAPL_CALL), id_leg(AAPL_CALL_2, "sell")]
    )

    assert requests(http) == [
        by_id_read(AAPL_CALL),
        by_id_read(AAPL_CALL_2),
        INSTRUMENT_READ,
        INSTRUMENT_READ,
        ("GET", AAPL_CHAIN_URL, {}, None),
        LISTING,
        order_post(spread_body([("buy", AAPL_CALL), ("sell", AAPL_CALL_2)])),
    ]


def test_an_spxw_id_leg_in_an_aapl_spread_is_refused_by_the_tradable_chain_rule(
    client: Client, http: HttpMock
):
    answer_by_id(http, AAPL_CALL)
    answer_by_id(http, SPXW_CALL)
    answer_aapl_instrument(http)

    with pytest.raises(
        ValueError,
        match=exactly(
            "spread[1] names an option of 'SPXW', which is not on 'AAPL''s tradable chain"
        ),
    ):
        client.order_option_spread(
            "AAPL", 2, "debit", "0.35", spread=[id_leg(AAPL_CALL), id_leg(SPXW_CALL, "sell")]
        )

    assert requests(http) == [by_id_read(AAPL_CALL), by_id_read(SPXW_CALL), INSTRUMENT_READ]
    assert index_reads(http) == []


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        pytest.param({"json": page()}, UnknownSymbolError, id="no-record"),
        pytest.param(
            {"json": page({"symbol": "SPX", "tradable_chain_ids": []})},
            NoTradableChainError,
            id="no-chains",
        ),
        pytest.param(
            {"status": 500, "json": {"detail": "<synthetic>"}}, RequestRefusedError, id="500"
        ),
    ],
)
def test_the_index_record_s_errors_reach_the_caller_with_no_order_sent(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer_by_id(http, SPXW_CALL)
    answer_by_id(http, SPXW_CALL_2)
    answer_index(http, "SPX", [], **reply)

    with pytest.raises(error):
        client.order_option_credit_spread(
            "SPX", 2, "0.35", spread=[id_leg(SPXW_CALL), id_leg(SPXW_CALL_2, "sell")]
        )

    assert requests(http) == [by_id_read(SPXW_CALL), by_id_read(SPXW_CALL_2), index_read("SPX")]
    assert account_reads(http) == []
    assert order_posts(http) == []


def test_an_inactive_opening_id_leg_on_an_index_spread_sends_no_index_read(
    client: Client, http: HttpMock
):
    # A synthetic state: every captured option record is "active".
    answer_by_id(http, SPXW_CALL, json=by_id_record(SPXW_CALL, state="inactive"))
    answer_by_id(http, SPXW_CALL_2)
    answer_index(http, "SPX", [SPX_CHAIN, SPXW_CHAIN])
    answer_placement(http)

    with pytest.raises(InactiveOptionError):
        client.order_option_spread(
            "SPX",
            2,
            "debit",
            "0.35",
            spread=[id_leg(SPXW_CALL, effect="open"), id_leg(SPXW_CALL_2, "sell", effect="open")],
        )

    assert requests(http) == [by_id_read(SPXW_CALL)]


# The rule itself


def underlyings(client: Client, symbol: str, id_legs: list[tuple[int, FoundOption]]) -> None:
    """Run the rule on legs by id, each at its position with its found option."""
    legs = [SpreadLeg(index, IdTarget(found.id), "open", "buy", 1) for index, found in id_legs]
    options = [found for _, found in id_legs]
    return run_routine(client, check_leg_underlyings(client._state, symbol, legs, options))


def check(client: Client, symbol: str, id_legs: list[tuple[int, FoundOption]]) -> None:
    assert underlyings(client, symbol, id_legs) is None


def test_no_id_leg_on_an_index_sends_nothing(client: Client, http: HttpMock):
    check(client, "SPX", [])

    assert http.calls == []


def test_listed_id_legs_pass_after_exactly_one_index_read(client: Client, http: HttpMock):
    answer_index(http, "SPX", [SPX_CHAIN, SPXW_CHAIN])

    check(
        client,
        "SPX",
        [(0, found_option(by_id_record(SPXW_CALL))), (1, found_option(by_id_record(SPXW_CALL_2)))],
    )

    assert requests(http) == [index_read("SPX")]


def test_chain_ids_are_compared_ignoring_case(client: Client, http: HttpMock):
    answer_index(http, "SPX", [SPXW_CHAIN.upper()])

    check(client, "SPX", [(0, found_option(by_id_record(SPXW_CALL)))])

    assert SPXW_CALL.chain_id == SPXW_CHAIN.lower()
    assert requests(http) == [index_read("SPX")]


def test_an_option_without_a_chain_id_is_refused(client: Client, http: HttpMock):
    answer_index(http, "SPX", [SPX_CHAIN, SPXW_CHAIN])
    record = by_id_record(SPXW_CALL)
    del record["chain_id"]

    with pytest.raises(ValueError, match=exactly(unlisted(0, "SPXW", "SPX"))):
        underlyings(client, "SPX", [(0, found_option(record))])


def test_the_first_unlisted_leg_is_named(client: Client, http: HttpMock):
    answer_index(http, "XSP", [CHAINS["XSP"]])
    legs = [(2, found_option(by_id_record(AAPL_CALL))), (3, found_option(by_id_record(SPXW_CALL)))]

    with pytest.raises(ValueError, match=exactly(unlisted(2, "AAPL", "XSP"))):
        underlyings(client, "XSP", legs)


def test_a_stock_symbol_s_id_legs_send_only_the_instrument_read(client: Client, http: HttpMock):
    answer_aapl_instrument(http)

    check(
        client,
        "AAPL",
        [(0, found_option(by_id_record(AAPL_CALL))), (1, found_option(by_id_record(AAPL_CALL_2)))],
    )

    assert requests(http) == [INSTRUMENT_READ]
