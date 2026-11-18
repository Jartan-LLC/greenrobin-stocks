"""Single-leg orders on an index listing several chains, and CAP-009's lookup failures.

CAP-004 ST-001 AC-001-3 and AC-001-3b, on both clients over the real CAP-009 index path:
"two-chain SPX" is a record for ``SPX`` listing its own chain, then its daily ``SPXW`` chain.
"""

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    IncompleteResponseError,
    NoTradableChainError,
    OptionNotFoundError,
    UnknownSymbolError,
)
from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    CONTRACT_METHODS,
    LISTING,
    OPTION_CHAINS,
    SPX_CHAIN,
    SPXW_CHAIN,
    TWO_CHAINS,
    Option,
    account_reads,
    answer_index,
    answer_placement,
    answer_two_chains,
    chain_page,
    index_read,
    order_post,
    order_posts,
    page,
    requests,
    single_leg,
    single_leg_expected,
    two_chain_lookup,
)

pytestmark = pytest.mark.unit

# The contract asked on SPX; the option found on the SPXW chain is ``asked`` "on SPXW".
ASKED = Option("SPX contract 6000", SPX_CHAIN, "SPX", "6000")
FOUND_ON_SPXW = Option("SPX contract 6000 on SPXW", SPXW_CHAIN, "SPXW", "6000")
FOUND_ON_SPX = Option("SPX contract 6000 on SPX", SPX_CHAIN, "SPX", "6000")


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_the_option_comes_from_the_one_chain_whose_search_matches(
    client: Client, http: HttpMock, name: str
):
    answer_two_chains(http, ASKED, in_spx=False, in_spxw=True)
    answer_placement(http)

    single_leg(client, name, ASKED, "SPX")

    assert requests(http) == [
        *two_chain_lookup(ASKED),
        LISTING,
        order_post(single_leg_expected(name, FOUND_ON_SPXW)),
    ]


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_a_contract_both_chains_list_raises_ambiguous_naming_both(
    client: Client, http: HttpMock, name: str
):
    answer_two_chains(http, ASKED, in_spx=True, in_spxw=True)

    with pytest.raises(AmbiguousOptionError) as raised:
        single_leg(client, name, ASKED, "SPX")

    assert set(raised.value.candidate_ids) == {FOUND_ON_SPX.id, FOUND_ON_SPXW.id}
    assert requests(http) == two_chain_lookup(ASKED)
    assert account_reads(http) == []
    assert order_posts(http) == []


def test_an_index_without_a_record_raises_unknown_symbol(client: Client, http: HttpMock):
    answer_index(http, "SPX", [], json=page())

    with pytest.raises(UnknownSymbolError):
        single_leg(client, "order_buy_option_limit", ASKED, "SPX")

    assert requests(http) == [index_read("SPX")]


def test_an_index_listing_no_chain_raises_no_tradable_chain(client: Client, http: HttpMock):
    answer_index(http, "SPX", [])

    with pytest.raises(NoTradableChainError):
        single_leg(client, "order_buy_option_market", ASKED, "SPX")

    assert requests(http) == [index_read("SPX")]


def test_a_listed_chain_missing_from_its_page_raises_incomplete(client: Client, http: HttpMock):
    answer_index(http, "SPX", [chain_id for chain_id, _ in TWO_CHAINS])
    http.get(OPTION_CHAINS, query={"ids": SPX_CHAIN}, json=chain_page(SPX_CHAIN, "SPX"))
    http.get(OPTION_CHAINS, query={"ids": SPXW_CHAIN}, json=page())

    with pytest.raises(IncompleteResponseError):
        single_leg(client, "order_sell_option_limit", ASKED, "SPX")

    assert order_posts(http) == []
    assert account_reads(http) == []


def test_no_match_on_any_chain_raises_option_not_found(client: Client, http: HttpMock):
    answer_two_chains(http, ASKED, in_spx=False, in_spxw=False)

    with pytest.raises(OptionNotFoundError):
        single_leg(client, "order_buy_option_stop_limit", ASKED, "SPX")

    assert requests(http) == two_chain_lookup(ASKED)
