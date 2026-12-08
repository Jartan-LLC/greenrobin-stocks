"""Currency pairs and the pair lookup: models with exact increments, raising lookups.

Every lookup reads the whole pairs list again: nothing is remembered between calls or
shared between clients.
"""

import asyncio
from collections.abc import Callable
from decimal import Decimal
from typing import Any, cast

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    CryptoCurrency,
    CurrencyPair,
    GreenrobinStocksError,
    IncompleteResponseError,
    RequestFailedError,
    RequestRefusedError,
    UnknownCryptoPairError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    DOGE_PAIR_ID,
    PAGE_FAILURES,
    PAIRS_URL,
    QUOTE_PAIR_ID,
    UNREADABLE_OTHER_PAIRS,
    Failure,
    assert_not_logged_instead,
    assert_nothing_logged,
    fixture,
    next_link,
    on_client,
    on_symbol,
    order_quote,
    page,
    pair,
    pairs_page,
    quote_url,
    register_pages,
    sent_requests,
    watch_logs,
)
from tests.harness import build_client

pytestmark = pytest.mark.unit

NUMBERS = ("min_order_price_increment", "min_order_quantity_increment")
SIZES = ("min_order_size", "max_order_size")


def doge_page() -> dict[str, Any]:
    return pairs_page(pair("DOGE", DOGE_PAIR_ID))


# The committed pairs read as models, every digit kept


def test_the_pairs_read_as_models_in_order(client: Client, http: HttpMock):
    sent = fixture("get_crypto_currency_pairs")["results"]
    http.get(PAIRS_URL, query={}, json=fixture("get_crypto_currency_pairs"))

    pairs = client.get_crypto_currency_pairs()

    assert len(pairs) == 9
    assert [p.id for p in pairs] == [item["id"] for item in sent]
    for result, item in zip(pairs, sent, strict=True):
        assert isinstance(result, CurrencyPair)
        assert result.raw == item
        for name in (*NUMBERS, *SIZES):
            value = getattr(result, name)
            assert isinstance(value, Decimal)
            assert value == Decimal(item[name])
            assert value.as_tuple() == Decimal(item[name]).as_tuple()
        assert result.symbol == item["symbol"]
        assert result.name == item["name"]
        assert result.tradability == item["tradability"]
        assert result.display_only is item["display_only"]


def test_a_price_increment_keeps_every_digit(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=fixture("get_crypto_currency_pairs"))

    first = client.get_crypto_currency_pairs()[0]

    assert first.min_order_price_increment == Decimal("0.000000055555555555")
    assert first.display_only is True


def test_the_asset_and_quote_currencies_are_nested_models(client: Client, http: HttpMock):
    sent = fixture("get_crypto_currency_pairs")["results"][0]
    http.get(PAIRS_URL, query={}, json=fixture("get_crypto_currency_pairs"))

    first = client.get_crypto_currency_pairs()[0]

    asset, quote = first.asset_currency, first.quote_currency
    assert isinstance(asset, CryptoCurrency)
    assert isinstance(quote, CryptoCurrency)
    assert asset.raw == sent["asset_currency"]
    assert quote.raw == sent["quote_currency"]
    assert asset.code == "ORBIO"
    assert asset.id == sent["asset_currency"]["id"]
    assert asset.name == sent["asset_currency"]["name"]
    assert asset.type == "cryptocurrency"
    assert asset.increment == Decimal("0.000000000000000005")
    assert quote.code == "USD"
    assert quote.type == "fiat"


# The pairs of every page; a later page failing raises


def test_the_pairs_of_every_page_are_read(client: Client, http: HttpMock):
    items = fixture("get_crypto_currency_pairs")["results"]
    register_pages(http, PAIRS_URL, items, per_page=4, query={})

    pairs = client.get_crypto_currency_pairs()

    assert [p.id for p in pairs] == [item["id"] for item in items]
    assert len(http.calls) == 3


def test_a_later_pairs_page_failing_raises(client: Client, http: HttpMock):
    second = next_link(PAIRS_URL, {}, 1)
    http.get(PAIRS_URL, query={}, json={"next": second, "results": [pair("DOGE", DOGE_PAIR_ID)]})
    http.get(second, status=500)

    with pytest.raises(RequestRefusedError) as raised:
        client.get_crypto_currency_pairs()

    assert raised.value.status == 500


# Every method that reads the pairs raises the request path's exception

PAIR_READERS: list[Any] = [
    pytest.param(
        on_client(lambda c: c.get_crypto_currency_pairs()), id="get_crypto_currency_pairs"
    ),
    pytest.param(on_client(lambda c: c.get_crypto_info("DOGE")), id="get_crypto_info"),
    pytest.param(on_client(lambda c: c.get_crypto_id("DOGE")), id="get_crypto_id"),
    pytest.param(
        on_client(lambda c: c.get_crypto_info_by_id(DOGE_PAIR_ID)), id="get_crypto_info_by_id"
    ),
    pytest.param(on_client(lambda c: c.get_crypto_quote("DOGE")), id="get_crypto_quote"),
    pytest.param(
        on_client(lambda c: c.get_crypto_historicals("DOGE")), id="get_crypto_historicals"
    ),
]


@pytest.mark.parametrize("call", PAIR_READERS)
@pytest.mark.parametrize("failure", PAGE_FAILURES)
def test_a_failed_pairs_read_raises_from_every_method(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    failure: Failure,
):
    reply, expected = failure
    watch_logs(caplog)
    http.get(PAIRS_URL, query={}, **reply)

    with pytest.raises(expected):
        call(client)

    assert sent_requests(http) == [("GET", PAIRS_URL)]
    assert_not_logged_instead(caplog)


# A symbol is trimmed and upper-cased, then matched to the asset code


@pytest.mark.parametrize("symbol", ["DOGE", "doge", " DOGE ", "\tDoge\n"])
def test_a_symbol_finds_its_pair(client: Client, http: HttpMock, symbol: str):
    http.get(PAIRS_URL, query={}, json=doge_page())

    result = client.get_crypto_info(symbol)

    assert isinstance(result, CurrencyPair)
    assert result.id == DOGE_PAIR_ID
    assert result.asset_currency is not None
    assert result.asset_currency.code == "DOGE"


@pytest.mark.parametrize("symbol", ["DOGE", "doge", " DOGE "])
def test_a_symbol_gives_its_pair_id(client: Client, http: HttpMock, symbol: str):
    http.get(PAIRS_URL, query={}, json=doge_page())

    result = client.get_crypto_id(symbol)

    assert type(result) is str
    assert result == DOGE_PAIR_ID


def test_the_first_of_two_pairs_for_one_asset_is_found(client: Client, http: HttpMock):
    http.get(
        PAIRS_URL,
        query={},
        json=pairs_page(pair("DOGE", DOGE_PAIR_ID), pair("DOGE", QUOTE_PAIR_ID)),
    )

    assert client.get_crypto_id("DOGE") == DOGE_PAIR_ID


# An unknown symbol raises, carrying the symbol as given

SYMBOL_LOOKUPS: list[Any] = [
    pytest.param(on_symbol(lambda c, s: c.get_crypto_info(s)), id="get_crypto_info"),
    pytest.param(on_symbol(lambda c, s: c.get_crypto_id(s)), id="get_crypto_id"),
]


@pytest.mark.parametrize("lookup", SYMBOL_LOOKUPS)
def test_an_unknown_symbol_raises(
    client: Client, http: HttpMock, lookup: Callable[[Client, str], object]
):
    http.get(PAIRS_URL, query={}, json=doge_page())

    with pytest.raises(UnknownCryptoPairError) as raised:
        lookup(client, " nope ")

    error = raised.value
    assert isinstance(error, GreenrobinStocksError)
    assert error.symbol == " nope "
    assert error.crypto_id is None
    assert str(error) == "no crypto pair has asset code ' nope '"


def test_a_pair_without_an_asset_currency_matches_no_symbol(client: Client, http: HttpMock):
    without_asset = pair("DOGE", DOGE_PAIR_ID)
    del without_asset["asset_currency"]
    without_code = pair("DOGE", QUOTE_PAIR_ID)
    del without_code["asset_currency"]["code"]
    http.get(PAIRS_URL, query={}, json=pairs_page(without_asset, without_code))

    with pytest.raises(UnknownCryptoPairError):
        client.get_crypto_info("DOGE")


@pytest.mark.parametrize(
    "lookup",
    [
        pytest.param(on_symbol(lambda c, s: c.get_crypto_id(s)), id="get_crypto_id"),
        pytest.param(on_symbol(lambda c, s: c.get_crypto_quote(s)), id="get_crypto_quote"),
        pytest.param(
            on_symbol(lambda c, s: c.get_crypto_historicals(s)), id="get_crypto_historicals"
        ),
    ],
)
def test_a_matched_pair_without_an_id_raises_incomplete_response_error(
    client: Client, http: HttpMock, lookup: Callable[[Client, str], object]
):
    without_id = pair("DOGE", DOGE_PAIR_ID)
    del without_id["id"]
    http.get(PAIRS_URL, query={}, json=pairs_page(without_id))

    with pytest.raises(IncompleteResponseError) as raised:
        lookup(client, "DOGE")

    error = raised.value
    assert not isinstance(error, RequestFailedError)
    assert (error.field, error.subject) == ("id", "DOGE")
    assert str(error) == "Robinhood's answer for 'DOGE' has no id"
    assert sent_requests(http) == [("GET", PAIRS_URL)]


# A symbol that isn't a string, or is blank, raises before any request


@pytest.mark.parametrize("lookup", SYMBOL_LOOKUPS)
@pytest.mark.parametrize(
    "symbol", [5, None, b"DOGE", ["DOGE"]], ids=["int", "None", "bytes", "list"]
)
def test_a_symbol_that_is_not_a_string_raises_before_any_request(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    lookup: Callable[[Client, object], object],
    symbol: object,
):
    watch_logs(caplog)

    with pytest.raises(TypeError, match=rf"^symbol must be a str, not {type(symbol).__name__}$"):
        lookup(client, symbol)

    assert http.calls == []
    assert_nothing_logged(caplog)


@pytest.mark.parametrize("lookup", SYMBOL_LOOKUPS)
@pytest.mark.parametrize("symbol", ["", "   ", "\t\n"], ids=["empty", "spaces", "whitespace"])
def test_a_blank_symbol_raises_before_any_request(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    lookup: Callable[[Client, str], object],
    symbol: str,
):
    watch_logs(caplog)

    with pytest.raises(ValueError, match=r"^symbol must name a crypto asset, got ") as raised:
        lookup(client, symbol)

    assert str(raised.value).endswith(repr(symbol))
    assert http.calls == []
    assert_nothing_logged(caplog)


# A pair by its id


def test_an_id_finds_its_pair(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=doge_page())

    result = client.get_crypto_info_by_id(DOGE_PAIR_ID)

    assert isinstance(result, CurrencyPair)
    assert result.id == DOGE_PAIR_ID
    assert sent_requests(http) == [("GET", PAIRS_URL)]


@pytest.mark.parametrize(("crypto_id", "kind"), [(None, "NoneType"), (7, "int"), (b"a", "bytes")])
def test_a_non_str_pair_id_is_refused_before_any_request(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, crypto_id: Any, kind: str
):
    watch_logs(caplog)

    with pytest.raises(TypeError, match=rf"^crypto_id must be a str, not {kind}$"):
        client.get_crypto_info_by_id(crypto_id)

    assert http.calls == []
    assert_nothing_logged(caplog)


# An unknown id raises naming it; a 404 is the request path's


def test_an_unknown_id_raises_naming_it(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=fixture("get_crypto_currency_pairs"))

    with pytest.raises(UnknownCryptoPairError) as raised:
        client.get_crypto_info_by_id(DOGE_PAIR_ID)

    error = raised.value
    assert error.crypto_id == DOGE_PAIR_ID
    assert error.symbol is None
    assert str(error) == f"no crypto pair has id {DOGE_PAIR_ID!r}"


def test_a_pairs_read_answered_404_raises_the_request_paths_error(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_crypto_info_by_id(DOGE_PAIR_ID)

    assert raised.value.status == 404


# A lookup reads its match key on every pair and builds only the pair it finds: a malformed
# key raises wherever it is listed, another pair's other fields are ignored, and the full list
# still raises on any pair it can't read

# Each lookup, with the key it matches on.
LOOKUPS: list[tuple[str, str, Callable[[Client], object]]] = [
    ("get_crypto_info", "code", on_client(lambda c: c.get_crypto_info("DOGE").id)),
    ("get_crypto_id", "code", on_client(lambda c: c.get_crypto_id("DOGE"))),
    (
        "get_crypto_info_by_id",
        "id",
        on_client(lambda c: c.get_crypto_info_by_id(DOGE_PAIR_ID).id),
    ),
    ("get_crypto_quote", "code", on_client(lambda c: c.get_crypto_quote("DOGE").id)),
]
IGNORED_PAIRS = [
    pytest.param(lookup, case.values[0], id=f"{case.id}-{name}")
    for case in UNREADABLE_OTHER_PAIRS
    for name, key, lookup in LOOKUPS
    if key not in case.values[2]
]
MALFORMED_KEYS = [
    pytest.param(lookup, case.values[0], case.values[1], id=f"{case.id}-{name}")
    for case in UNREADABLE_OTHER_PAIRS
    for name, key, lookup in LOOKUPS
    if key in case.values[2]
]


@pytest.mark.parametrize(("lookup", "other"), IGNORED_PAIRS)
def test_another_pair_s_other_fields_don_t_stop_a_lookup(
    client: Client, http: HttpMock, lookup: Callable[[Client], object], other: Any
):
    http.get(PAIRS_URL, query={}, json=page(other, pair("DOGE", DOGE_PAIR_ID)))
    http.get(quote_url(DOGE_PAIR_ID), json=order_quote())

    assert lookup(client) == DOGE_PAIR_ID


@pytest.mark.parametrize(("lookup", "other", "message"), MALFORMED_KEYS)
def test_a_malformed_match_key_raises_wherever_it_is_listed(
    client: Client,
    http: HttpMock,
    lookup: Callable[[Client], object],
    other: Any,
    message: str,
):
    http.get(PAIRS_URL, query={}, json=page(pair("DOGE", DOGE_PAIR_ID), other))

    with pytest.raises(UnreadableFieldError, match=message):
        lookup(client)

    assert sent_requests(http) == [("GET", PAIRS_URL)]


@pytest.mark.parametrize(
    ("other", "message"),
    [pytest.param(*case.values[:2], id=case.id) for case in UNREADABLE_OTHER_PAIRS],
)
def test_the_full_pairs_list_raises_on_any_pair_a_field_can_t_read(
    client: Client, http: HttpMock, other: Any, message: str
):
    http.get(PAIRS_URL, query={}, json=page(pair("DOGE", DOGE_PAIR_ID), other))

    with pytest.raises(UnreadableFieldError, match=message):
        client.get_crypto_currency_pairs()


# The first match is the one built, so a later readable duplicate doesn't replace it.
UNREADABLE_MATCHES: list[Any] = [
    pytest.param(
        on_client(lambda c: c.get_crypto_info("DOGE")),
        DOGE_PAIR_ID,
        {"min_order_size": "not a number"},
        r"^CurrencyPair\.min_order_size: ",
        id="by-symbol-number",
    ),
    pytest.param(
        on_client(lambda c: c.get_crypto_quote("DOGE")),
        "not-a-uuid",
        {},
        r"^CurrencyPair\.id: expected a hyphenated UUID$",
        id="by-symbol-id-not-a-uuid",
    ),
    pytest.param(
        on_client(lambda c: c.get_crypto_info_by_id(DOGE_PAIR_ID)),
        DOGE_PAIR_ID,
        {"min_order_size": "not a number"},
        r"^CurrencyPair\.min_order_size: ",
        id="by-id-number",
    ),
    pytest.param(
        on_client(lambda c: c.get_crypto_info_by_id("not-a-uuid")),
        "not-a-uuid",
        {},
        r"^CurrencyPair\.id: expected a hyphenated UUID$",
        id="by-id-id-not-a-uuid",
    ),
]


@pytest.mark.parametrize(("lookup", "pair_id", "fields", "message"), UNREADABLE_MATCHES)
def test_a_found_pair_a_field_can_t_read_raises(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    lookup: Callable[[Client], object],
    pair_id: str,
    fields: dict[str, Any],
    message: str,
):
    unreadable = {**pair("DOGE", pair_id), **fields}
    duplicate = pair("DOGE", pair_id if pair_id == DOGE_PAIR_ID else QUOTE_PAIR_ID)
    http.get(PAIRS_URL, query={}, json=page(unreadable, duplicate))

    with pytest.raises(UnreadableFieldError, match=message):
        lookup(client)

    assert sent_requests(http) == [("GET", PAIRS_URL)]


def test_an_empty_id_matches_no_pair_without_an_id(client: Client, http: HttpMock):
    without_id = pair("DOGE", DOGE_PAIR_ID)
    without_id["id"] = ""
    http.get(PAIRS_URL, query={}, json=page(without_id))

    with pytest.raises(UnknownCryptoPairError):
        client.get_crypto_info_by_id("")


# Nothing is remembered; each call asks again


def test_each_pairs_call_sends_a_new_request(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=fixture("get_crypto_currency_pairs"))
    http.get(PAIRS_URL, query={}, json=doge_page())

    first = client.get_crypto_currency_pairs()
    second = client.get_crypto_currency_pairs()

    assert (len(first), len(second)) == (9, 10)
    assert len(http.calls) == 2


def test_a_lookup_that_raised_asks_again(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=fixture("get_crypto_currency_pairs"))
    http.get(PAIRS_URL, query={}, json=doge_page())

    with pytest.raises(UnknownCryptoPairError):
        client.get_crypto_id("DOGE")
    found = client.get_crypto_id("DOGE")

    assert found == DOGE_PAIR_ID
    assert len(http.calls) == 2


def test_a_lookup_that_succeeded_asks_again(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=doge_page())
    http.get(PAIRS_URL, query={}, json=pairs_page(pair("DOGE", QUOTE_PAIR_ID)))

    assert client.get_crypto_id("DOGE") == DOGE_PAIR_ID
    assert client.get_crypto_id("DOGE") == QUOTE_PAIR_ID
    assert len(http.calls) == 2


def test_two_clients_never_share_an_answer(
    http: HttpMock, harness_clients: tuple[type[Client], type[AsyncClient]]
):
    http.get(PAIRS_URL, query={}, json=doge_page())
    sync_cls, _ = harness_clients
    first = build_client(sync_cls, handler=http.handle)
    second = build_client(sync_cls, handler=http.handle)

    try:
        assert first.get_crypto_id("DOGE") == DOGE_PAIR_ID
        assert second.get_crypto_id("DOGE") == DOGE_PAIR_ID
    finally:
        for c in (first, second):
            cast("httpx2.Client", c._state.http).close()

    assert len(http.calls) == 2


def test_two_async_clients_never_share_an_answer(
    http: HttpMock, harness_clients: tuple[type[Client], type[AsyncClient]]
):
    http.get(PAIRS_URL, query={}, json=doge_page())
    _, async_cls = harness_clients

    async def both() -> list[str]:
        clients = [build_client(async_cls, handler=http.handle) for _ in range(2)]
        try:
            return [await c.get_crypto_id("DOGE") for c in clients]
        finally:
            for c in clients:
                await cast("httpx2.AsyncClient", c._state.http).aclose()

    assert asyncio.run(both()) == [DOGE_PAIR_ID, DOGE_PAIR_ID]
    assert len(http.calls) == 2
