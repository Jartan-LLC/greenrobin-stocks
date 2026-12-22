"""The joins on the real providers, on both clients.

The account join runs on the real account selection, the option join on the real lookups,
never a stub. A lookup failure on the second leg follows the first leg's reads and reaches
the caller unchanged, with no account read and no POST.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    ConnectionFailedError,
    DefaultAccountError,
    NoTradableChainError,
    OptionNotFoundError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbolError,
)
from greenrobin_stocks._accounts._selection.operations import LISTING_PARAMS
from tests.conftest import HttpMock, posts
from tests.option_orders.spreads.support import (
    ACCOUNTS_URL,
    CHAIN_READS,
    CONTRACT_LOOKUPS,
    INSTRUMENT_READ,
    INSTRUMENTS,
    LISTING,
    OPTION_ID,
    SECOND,
    SECOND_ID,
    SECOND_STRIKE,
    STRIKE,
    account_reads,
    answer_by_id,
    answer_contract_lookups,
    answer_instrument,
    answer_listing,
    answer_post,
    answer_search,
    by_id_read,
    contract_legs,
    entries,
    id_leg,
    instrument_page,
    marked,
    mixed_legs,
    requests,
    search,
    second_page,
)

pytestmark = pytest.mark.unit

ACCOUNT_URL_OF = {entry["account_number"]: entry["url"] for entry in entries()}


def spread(client: Client, **keywords: Any) -> object:
    values: dict[str, Any] = {"spread": contract_legs(), **keywords}
    return client.order_option_spread("aapl", 2, "debit", "0.35", **values)


# The account join


@pytest.mark.parametrize("listed", [entries(), None], ids=["default-first", "default-last"])
def test_the_marked_default_is_used_wherever_it_is_listed(
    client: Client, http: HttpMock, listed: list[dict[str, Any]] | None
):
    answer_contract_lookups(http)
    answer_listing(http, listed)
    answer_post(http)

    spread(client)

    ((_, _, body),) = posts(http)
    assert body["account"] == ACCOUNT_URL_OF["900000001"]


@pytest.mark.parametrize(
    "markers", [(False, False, False), (True, False, True)], ids=["none-marked", "two-marked"]
)
def test_no_single_default_raises_and_sends_no_order(
    client: Client, http: HttpMock, markers: tuple[bool, bool, bool]
):
    answer_contract_lookups(http)
    answer_listing(http, marked(*markers))
    answer_post(http)

    with pytest.raises(DefaultAccountError):
        spread(client)

    assert requests(http) == [*CONTRACT_LOOKUPS, *CHAIN_READS, LISTING]
    assert posts(http) == []


def test_an_unlisted_number_raises_value_error_after_the_listing_and_sends_no_order(
    client: Client, http: HttpMock
):
    answer_contract_lookups(http)
    answer_listing(http, entries())
    answer_post(http, "900000009")

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        spread(client, account_number="900000009")

    assert str(raised.value) == (
        "account_number isn't one of the accounts Robinhood lists for this login"
    )
    assert requests(http) == [*CONTRACT_LOOKUPS, *CHAIN_READS, LISTING]
    assert posts(http) == []


@pytest.mark.parametrize("given", [None, SECOND], ids=["no-number", "number"])
def test_a_malformed_listing_page_raises_after_the_listing_and_sends_no_order(
    client: Client, http: HttpMock, given: str | None
):
    answer_contract_lookups(http)
    http.get(ACCOUNTS_URL, query=LISTING_PARAMS, json={"results": "not a list"})
    answer_post(http, given)

    with pytest.raises(UnexpectedResponseError):
        spread(client, account_number=given)

    assert requests(http) == [*CONTRACT_LOOKUPS, *CHAIN_READS, LISTING]
    assert posts(http) == []


@pytest.mark.parametrize(
    ("number", "error"), [("", ValueError), ("../orders", ValueError), (12345, TypeError)]
)
def test_a_refused_account_number_sends_nothing(
    client: Client, http: HttpMock, number: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number"):
        spread(client, account_number=number)

    assert http.calls == []


def test_a_given_number_uses_that_account_read_from_the_listing(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_listing(http, entries())
    answer_post(http, SECOND)

    spread(client, account_number=SECOND)

    assert account_reads(http) == [LISTING]
    ((_, _, body),) = posts(http)
    assert body["account"] == ACCOUNT_URL_OF[SECOND]
    assert requests(http)[-1][2] == {"account_numbers": SECOND}


# The option join: the second leg's lookup fails after the first leg's reads


def two_matches() -> dict[str, Any]:
    page = second_page()
    twin = {**page["results"][0], "id": "5a1e0000-0000-4000-8000-0000000000aa"}
    page["results"].append(twin)
    return page


@pytest.mark.parametrize(
    ("page", "error"),
    [
        ({"next": None, "previous": None, "results": []}, OptionNotFoundError),
        (two_matches(), AmbiguousOptionError),
    ],
    ids=["no-match", "several-matches"],
)
def test_a_second_leg_matching_nothing_or_several_raises_unchanged(
    client: Client, http: HttpMock, page: dict[str, Any], error: type[Exception]
):
    answer_instrument(http)
    answer_search(http, STRIKE)
    answer_search(http, SECOND_STRIKE, json=page)
    answer_listing(http)
    answer_post(http)

    with pytest.raises(error):
        spread(client)

    assert requests(http) == CONTRACT_LOOKUPS
    assert account_reads(http) == []
    assert posts(http) == []


def unknown_symbol_page() -> dict[str, Any]:
    return {"next": None, "previous": None, "results": []}


def no_chain_page() -> dict[str, Any]:
    page = instrument_page()
    page["results"][0]["tradable_chain_id"] = None
    return page


@pytest.mark.parametrize(
    ("page", "error"),
    [(unknown_symbol_page(), UnknownSymbolError), (no_chain_page(), NoTradableChainError)],
    ids=["unknown-symbol", "no-tradable-chain"],
)
def test_a_contract_leg_after_an_id_leg_failing_on_its_symbol_raises_unchanged(
    client: Client, http: HttpMock, page: dict[str, Any], error: type[Exception]
):
    answer_by_id(http, OPTION_ID)
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=page)
    answer_listing(http)
    answer_post(http)
    legs = [id_leg(), contract_legs()[1]]

    with pytest.raises(error):
        spread(client, spread=legs)

    assert requests(http) == [by_id_read(OPTION_ID), INSTRUMENT_READ]
    assert account_reads(http) == []
    assert posts(http) == []


def test_a_second_leg_by_id_answered_404_raises_option_not_found(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_by_id(http, SECOND_ID, status=404, json={"detail": "Not found."})
    answer_listing(http)
    answer_post(http)

    with pytest.raises(OptionNotFoundError) as raised:
        spread(client, spread=mixed_legs())

    assert raised.value.option_id == SECOND_ID
    assert requests(http) == [INSTRUMENT_READ, search(STRIKE), by_id_read(SECOND_ID)]
    assert posts(http) == []


def test_a_second_legs_search_answered_500_raises_the_request_paths_error(
    client: Client, http: HttpMock
):
    answer_instrument(http)
    answer_search(http, STRIKE)
    answer_search(http, SECOND_STRIKE, status=500, json={"detail": "synthetic"})
    answer_listing(http)
    answer_post(http)

    with pytest.raises(RequestRefusedError) as raised:
        spread(client)

    assert raised.value.status == 500
    assert requests(http) == CONTRACT_LOOKUPS
    assert account_reads(http) == []
    assert posts(http) == []


def test_a_second_legs_transport_failure_sends_no_order(client: Client, http: HttpMock):
    answer_instrument(http)
    answer_search(http, STRIKE)
    answer_search(http, SECOND_STRIKE, body=httpx2.ConnectError("synthetic"))
    answer_post(http)

    with pytest.raises(ConnectionFailedError):
        spread(client)

    assert requests(http) == CONTRACT_LOOKUPS
    assert posts(http) == []
