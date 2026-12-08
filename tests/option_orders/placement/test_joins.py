"""The account and option joins on the real providers, through the methods, on both clients.

The account is chosen by the real selection operations over the copied listing; the option
by the real lookups over the copied lookup fixtures, never a stub. Each provider failure
reaches the caller unchanged with no order POST, and an option failure with no account read.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    DefaultAccountError,
    NoTradableChainError,
    OptionNotFoundError,
    UnexpectedResponseError,
    UnknownSymbolError,
)
from greenrobin_stocks._accounts._selection.operations import LISTING_PARAMS
from tests.conftest import HttpMock, posts
from tests.option_orders.placement.support import (
    ACCOUNTS_URL,
    CONTRACT_METHODS,
    CONTRACT_QUERY,
    ID_METHODS,
    INSTRUMENTS,
    LISTING,
    METHODS,
    OPTION_INSTRUMENTS,
    OPTION_URL,
    SECOND,
    answer_listing,
    answer_lookup,
    answer_post,
    entries,
    instrument_page,
    lookup_requests,
    marked,
    option_page,
    place,
    requests,
)

pytestmark = pytest.mark.unit

OTHER_ID = "00000000-0000-4000-8000-000000000002"


# The default account


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize(
    ("markers", "count"),
    [((False, False, False), 0), ((True, False, True), 2)],
    ids=["none-marked", "two-marked"],
)
def test_no_single_default_raises_default_account_error_and_sends_no_order(
    client: Client, http: HttpMock, name: str, markers: tuple[bool, ...], count: int
):
    answer_lookup(http, name)
    answer_listing(http, marked(*markers))
    answer_post(http)

    with pytest.raises(DefaultAccountError) as raised:
        place(client, name)

    assert (raised.value.listed, raised.value.marked) == (3, count)
    assert requests(http) == [*lookup_requests(name), LISTING]
    assert posts(http) == []


@pytest.mark.parametrize("name", METHODS)
def test_an_unlisted_number_raises_value_error_after_the_listing_and_sends_no_order(
    client: Client, http: HttpMock, name: str
):
    answer_lookup(http, name)
    answer_listing(http, entries())
    answer_post(http, "900000009")

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        place(client, name, account_number="900000009")

    assert str(raised.value) == (
        "account_number isn't one of the accounts Robinhood lists for this login"
    )
    assert requests(http) == [*lookup_requests(name), LISTING]
    assert posts(http) == []


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("given", [None, SECOND], ids=["no-number", "number"])
def test_a_malformed_listing_page_raises_after_the_listing_and_sends_no_order(
    client: Client, http: HttpMock, name: str, given: str | None
):
    answer_lookup(http, name)
    http.get(ACCOUNTS_URL, query=LISTING_PARAMS, json={"results": "not a list"})
    answer_post(http, given)

    with pytest.raises(UnexpectedResponseError):
        place(client, name, account_number=given)

    assert requests(http) == [*lookup_requests(name), LISTING]
    assert posts(http) == []


# The option


def search_page(*results: dict[str, Any]) -> dict[str, Any]:
    return {"next": None, "previous": None, "results": list(results)}


def other_option() -> dict[str, Any]:
    record: dict[str, Any] = option_page()["results"][0]
    record["id"] = OTHER_ID
    record["url"] = f"{OPTION_INSTRUMENTS}{OTHER_ID}/"
    return record


def no_chain() -> dict[str, Any]:
    page = instrument_page()
    page["results"][0]["tradable_chain_id"] = None
    return page


def answer_everything_after_the_lookup(http: HttpMock) -> None:
    answer_listing(http)
    answer_post(http)


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_no_matching_option_raises_option_not_found_with_no_account_read_or_order(
    client: Client, http: HttpMock, name: str
):
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instrument_page())
    http.get(OPTION_INSTRUMENTS, query=CONTRACT_QUERY, json=search_page())
    answer_everything_after_the_lookup(http)

    with pytest.raises(OptionNotFoundError) as raised:
        place(client, name)

    assert (raised.value.symbol, raised.value.option_type) == ("AAPL", "call")
    assert requests(http) == lookup_requests(name)


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_several_matching_options_raise_ambiguous_with_no_account_read_or_order(
    client: Client, http: HttpMock, name: str
):
    first = option_page()["results"][0]
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instrument_page())
    http.get(OPTION_INSTRUMENTS, query=CONTRACT_QUERY, json=search_page(first, other_option()))
    answer_everything_after_the_lookup(http)

    with pytest.raises(AmbiguousOptionError) as raised:
        place(client, name)

    assert raised.value.candidate_ids == (first["id"], OTHER_ID)
    assert requests(http) == lookup_requests(name)


@pytest.mark.parametrize("name", CONTRACT_METHODS)
@pytest.mark.parametrize(
    ("instruments", "error"),
    [
        pytest.param(no_chain(), NoTradableChainError, id="no-tradable-chain"),
        pytest.param(search_page(), UnknownSymbolError, id="unknown-symbol"),
    ],
)
def test_a_symbol_without_a_chain_or_unknown_raises_after_the_instrument_read_alone(
    client: Client, http: HttpMock, name: str, instruments: dict[str, Any], error: type[Exception]
):
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instruments)
    answer_everything_after_the_lookup(http)

    with pytest.raises(error):
        place(client, name)

    assert requests(http) == [lookup_requests(name)[0]]


@pytest.mark.parametrize("name", ID_METHODS)
def test_an_unknown_option_id_raises_option_not_found_with_no_account_read_or_order(
    client: Client, http: HttpMock, name: str
):
    http.get(OPTION_URL, query={}, status=404, json={"detail": "Not found."})
    answer_everything_after_the_lookup(http)

    with pytest.raises(OptionNotFoundError) as raised:
        place(client, name)

    assert raised.value.option_id is not None
    assert requests(http) == lookup_requests(name)


@pytest.mark.parametrize("name", CONTRACT_METHODS)
@pytest.mark.parametrize("value", ["2026-1-2", "2026-02-30", "tomorrow"])
def test_a_refused_expiration_date_is_raised_before_any_request(
    client: Client, http: HttpMock, name: str, value: str
):
    answer_lookup(http, name)
    answer_everything_after_the_lookup(http)

    with pytest.raises(ValueError, match=r"^expiration_date must be a calendar day written "):
        place(client, name, expiration_date=value)

    assert http.calls == []


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_a_refused_symbol_is_raised_by_the_lookup_before_any_request(
    client: Client, http: HttpMock, name: str
):
    answer_lookup(http, name)
    answer_everything_after_the_lookup(http)

    with pytest.raises(ValueError, match="symbol"):
        place(client, name, symbol="  ")

    assert http.calls == []


@pytest.mark.parametrize("name", ID_METHODS)
@pytest.mark.parametrize(
    ("value", "error"), [("", ValueError), ("a/b", ValueError), (7, TypeError)]
)
def test_a_refused_option_id_is_raised_by_the_lookup_before_any_request(
    client: Client, http: HttpMock, name: str, value: object, error: type[Exception]
):
    answer_lookup(http, name)
    answer_everything_after_the_lookup(http)

    with pytest.raises(error, match="option_id"):
        place(client, name, option_id=value)

    assert http.calls == []
