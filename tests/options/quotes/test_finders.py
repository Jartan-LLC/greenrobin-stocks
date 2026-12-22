"""The finders on batched market data, on both clients.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent: one
instrument lookup and one search per ticker, then the market data of every option kept in
batches of ``MARKET_DATA_BATCH``.
"""

import datetime
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    LoginRequiredError,
    NoTradableChain,
    OptionInstrument,
    OptionNotFoundError,
    OptionQuote,
    QuotedOption,
    RequestRefusedError,
    UnknownSymbol,
)
from tests.conftest import HttpMock
from tests.options.quotes.fixtures import (
    EXPIRATION_OPTION_ID,
    OPTION_ID,
    OPTION_INSTRUMENTS,
    answer_instrument,
    answer_market_data,
    answer_search,
    assert_no_option_record_read,
    batch,
    entry,
    instrument_page,
    instrument_request,
    instrument_url,
    load,
    market_data_request,
    market_data_requests,
    option,
    page,
    search_request,
    sent,
    strike_entries,
    strike_options,
)

pytestmark = pytest.mark.unit

DATE = {"expiration_dates": "2026-01-02"}
STRIKE = {"strike_price": "122.5555"}
# Each finder's call after the tickers, and the filters its search sends.
FINDERS: dict[str, tuple[tuple[Any, ...], dict[str, Any], dict[str, str]]] = {
    "find_options_by_expiration": (("2026-01-02",), {}, DATE),
    "find_options_by_strike": (("122.5555",), {}, STRIKE),
    "find_options_by_expiration_and_strike": (("2026-01-02", "122.5555"), {}, DATE | STRIKE),
    "find_options_by_specific_profitability": ((), {"expiration_date": "2026-01-02"}, DATE),
}
TYPED_FINDERS = [name for name in FINDERS if name != "find_options_by_specific_profitability"]
AT_NINE_THIRTY = datetime.datetime(2026, 1, 2, 9, 30, tzinfo=datetime.UTC)


def find(client: Client, name: str, symbols: Any, **extra: Any) -> list[Any]:
    args, kwargs, _ = FINDERS[name]
    return getattr(client, name)(symbols, *args, **kwargs, **extra)


def ids_of(results: list[Any]) -> list[str | None]:
    return [r.option.id if isinstance(r, QuotedOption) else None for r in results]


def answer_strike_search(http: HttpMock) -> list[str]:
    answer_instrument(http, json=load("find_options_by_strike"))
    answer_search(http, load("find_options_by_strike", 3), **STRIKE)
    return [record["id"] for record in strike_options()]


def test_strike_finder_returns_each_option_with_its_market_data_in_three_requests(
    client: Client, http: HttpMock
):
    option_ids = answer_strike_search(http)
    answer_market_data(http, option_ids, json=batch(*strike_entries()))

    results = client.find_options_by_strike("AAPL", "122.5555")

    assert len(results) == 16
    assert all(isinstance(r, QuotedOption) for r in results)
    quoted = [r for r in results if isinstance(r, QuotedOption)]
    assert [r.option.id for r in quoted] == option_ids
    for result, record, market in zip(quoted, strike_options(), strike_entries(), strict=True):
        assert isinstance(result.option, OptionInstrument)
        assert isinstance(result.quote, OptionQuote)
        assert result.option.raw == record
        assert result.quote.raw == market
        assert dict(result.raw) == {"option": record, "quote": market}
    assert sent(http) == [
        instrument_request(),
        search_request(**STRIKE),
        market_data_request(option_ids),
    ]
    assert_no_option_record_read(http)


@pytest.mark.parametrize("name", FINDERS)
def test_twenty_options_over_two_tickers_take_two_market_data_requests(
    client: Client, http: HttpMock, name: str
):
    filters = FINDERS[name][2]
    aapl = strike_options()
    msft = [option(n, "MSFT") for n in range(4)]
    answer_instrument(http)
    answer_search(http, page(*aapl), **filters)
    answer_instrument(http, "MSFT")
    answer_search(http, page(*msft), "MSFT", **filters)
    every_id = [record["id"] for record in aapl + msft]
    answer_market_data(http, every_id[:17])
    answer_market_data(http, every_id[17:])

    results = find(client, name, ["AAPL", "MSFT"])

    assert ids_of(results) == every_id
    assert [len(urls) for urls in market_data_requests(http)] == [17, 3]
    assert len(http.calls) == 6
    assert_no_option_record_read(http)


@pytest.mark.parametrize(
    ("name", "option_id"),
    [
        ("find_options_by_expiration", EXPIRATION_OPTION_ID),
        ("find_options_by_expiration_and_strike", OPTION_ID),
    ],
    ids=["expiration", "expiration-and-strike"],
)
@pytest.mark.parametrize(
    "expiration", ["2026-01-02", datetime.date(2026, 1, 2)], ids=["str", "date"]
)
def test_expiration_finders_search_the_date_on_the_committed_fixtures(
    client: Client, http: HttpMock, name: str, option_id: str, expiration: str | datetime.date
):
    # Each finder's captured fixtures are named after it.
    fixture = name
    args, _, filters = FINDERS[name]
    answer_instrument(http, json=load(fixture))
    answer_search(http, load(fixture, 3), **filters)
    answer_market_data(http, [option_id], json=load(fixture, 5))

    results = getattr(client, name)("AAPL", expiration, *args[1:])

    assert ids_of(results) == [option_id]
    assert results[0].quote.raw == load(fixture, 5)["results"][0]
    assert sent(http) == [
        instrument_request(),
        search_request(**filters),
        market_data_request([option_id]),
    ]


@pytest.mark.parametrize(
    "name",
    [
        "find_options_by_expiration",
        "find_options_by_expiration_and_strike",
        "find_options_by_specific_profitability",
    ],
)
def test_a_result_of_another_date_or_none_is_left_out_and_not_sent(
    client: Client, http: HttpMock, name: str
):
    kept = option(0)
    other_date = option(1, expiration_date="2026-01-09")
    no_date = option(2)
    del no_date["expiration_date"]
    answer_instrument(http)
    answer_search(http, page(other_date, kept, no_date), **FINDERS[name][2])
    answer_market_data(http, [kept["id"]])

    results = find(client, name, "AAPL")

    assert ids_of(results) == [kept["id"]]
    assert market_data_requests(http) == [[kept["url"]]]


def test_the_strike_finder_keeps_every_date(client: Client, http: HttpMock):
    other_date = option(1, expiration_date="2026-01-09")
    no_date = option(2)
    del no_date["expiration_date"]
    answer_instrument(http)
    answer_search(http, page(other_date, no_date), **STRIKE)
    answer_market_data(http, [other_date["id"], no_date["id"]])

    results = client.find_options_by_strike("AAPL", "122.5555")

    assert ids_of(results) == [other_date["id"], no_date["id"]]


@pytest.mark.parametrize(
    ("name", "extra"),
    [
        ("find_options_by_strike", {}),
        ("find_options_by_expiration_and_strike", {}),
        ("find_options_by_specific_profitability", {"strike_price": "122.5555"}),
    ],
    ids=["strike", "expiration-and-strike", "profitability"],
)
def test_a_result_of_another_strike_or_none_is_left_out_and_not_sent(
    client: Client, http: HttpMock, name: str, extra: dict[str, Any]
):
    kept = option(0)
    same_value = option(1, strike_price="122.55550000")
    other_strike = option(2, strike_price="125.0000")
    no_strike = option(3)
    del no_strike["strike_price"]
    answer_instrument(http)
    answer_search(
        http, page(other_strike, kept, no_strike, same_value), **FINDERS[name][2] | STRIKE
    )
    answer_market_data(http, [kept["id"], same_value["id"]])

    results = find(client, name, "AAPL", **extra)

    assert ids_of(results) == [kept["id"], same_value["id"]]
    assert market_data_requests(http) == [[kept["url"], same_value["url"]]]


@pytest.mark.parametrize("name", FINDERS)
def test_a_result_of_another_type_or_none_is_left_out_and_not_sent(
    client: Client, http: HttpMock, name: str
):
    kept = option(0)
    put = option(1, type="put")
    no_type = option(2)
    del no_type["type"]
    answer_instrument(http)
    answer_search(http, page(put, kept, no_type), **FINDERS[name][2], type="call")
    answer_market_data(http, [kept["id"]])

    results = find(client, name, "AAPL", option_type="call")

    assert ids_of(results) == [kept["id"]]
    assert market_data_requests(http) == [[kept["url"]]]


@pytest.mark.parametrize("name", TYPED_FINDERS)
def test_option_type_by_keyword_is_searched(client: Client, http: HttpMock, name: str):
    answer_instrument(http)
    answer_search(http, page(), **FINDERS[name][2], type="call")

    assert find(client, name, "AAPL", option_type=" Call ") == []
    assert sent(http)[-1] == search_request(**FINDERS[name][2], type="call")


@pytest.mark.parametrize("name", TYPED_FINDERS)
def test_option_type_by_position_is_refused(client: Client, http: HttpMock, name: str):
    args, _, _ = FINDERS[name]

    with pytest.raises(TypeError):
        getattr(client, name)("AAPL", *args, "call")

    assert http.calls == []


@pytest.mark.parametrize("name", FINDERS)
def test_empty_searches_give_an_empty_list_and_no_market_data_request(
    client: Client, http: HttpMock, name: str
):
    answer_instrument(http)
    answer_search(http, page(), **FINDERS[name][2])
    answer_instrument(http, "MSFT")
    answer_search(http, page(), "MSFT", **FINDERS[name][2])

    assert find(client, name, ["AAPL", "MSFT"]) == []
    assert market_data_requests(http) == []
    assert len(http.calls) == 4


@pytest.mark.parametrize("name", FINDERS)
def test_no_ticker_gives_an_empty_list_and_no_request(client: Client, http: HttpMock, name: str):
    assert find(client, name, []) == []
    assert http.calls == []


def test_no_ticker_still_checks_every_input(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="strike_price"):
        client.find_options_by_strike([], 122.5)  # type: ignore[arg-type]

    assert http.calls == []


@pytest.mark.parametrize("name", FINDERS)
def test_an_unknown_ticker_is_marked_between_the_others(client: Client, http: HttpMock, name: str):
    filters = FINDERS[name][2]
    aapl, msft = option(0), option(1, "MSFT")
    answer_instrument(http)
    answer_search(http, page(aapl), **filters)
    answer_instrument(http, "ZZZZ", json=page())
    answer_instrument(http, "MSFT")
    answer_search(http, page(msft), "MSFT", **filters)
    answer_market_data(http, [aapl["id"], msft["id"]])

    results = find(client, name, ["AAPL", "ZZZZ", "MSFT"])

    assert ids_of(results) == [aapl["id"], None, msft["id"]]
    assert results[1] == UnknownSymbol("ZZZZ")


@pytest.mark.parametrize("name", FINDERS)
def test_each_tickers_options_keep_their_own_quotes_around_an_unknown_ticker(
    client: Client, http: HttpMock, name: str
):
    filters = FINDERS[name][2]
    aapl = [option(0), option(1)]
    msft = [option(2, "MSFT"), option(3, "MSFT"), option(4, "MSFT")]
    asked = [record["id"] for record in aapl + msft]
    answer_instrument(http)
    answer_search(http, page(*aapl), **filters)
    answer_instrument(http, "ZZZZ", json=page())
    answer_instrument(http, "MSFT")
    answer_search(http, page(*msft), "MSFT", **filters)
    # Entries in reverse order, each with its own ask, so a quote read by position or
    # paired with another ticker's option shows.
    answer_market_data(
        http,
        asked,
        json=batch(*(entry(i, ask_price=f"{n}.00") for n, i in reversed(list(enumerate(asked))))),
    )

    results = find(client, name, ["AAPL", "ZZZZ", "MSFT"])

    assert ids_of(results) == [asked[0], asked[1], None, asked[2], asked[3], asked[4]]
    assert results[2] == UnknownSymbol("ZZZZ")
    quoted = [r for r in results if isinstance(r, QuotedOption)]
    assert [r.quote.instrument_id if r.quote else None for r in quoted] == asked
    assert [str(r.quote.ask_price) if r.quote else None for r in quoted] == [
        "0.00",
        "1.00",
        "2.00",
        "3.00",
        "4.00",
    ]
    assert market_data_requests(http) == [[instrument_url(i) for i in asked]]


@pytest.mark.parametrize("name", TYPED_FINDERS)
def test_a_finder_results_raw_keeps_a_field_both_payloads_carry(
    client: Client, http: HttpMock, name: str
):
    found = option(0)
    unquoted = option(1)
    answer_instrument(http)
    answer_search(http, page(found, unquoted), **FINDERS[name][2])
    market = entry(found["id"], state="synthetic-quote-state")
    answer_market_data(http, [found["id"], unquoted["id"]], json=batch(market, None))

    first, second = find(client, name, "AAPL")

    assert dict(first.raw) == {"option": found, "quote": market}
    assert first.raw["option"]["state"] == "active"
    assert first.raw["quote"]["state"] == "synthetic-quote-state"
    assert dict(second.raw) == {"option": unquoted, "quote": None}


def answer_chainless(http: HttpMock, symbol: str) -> None:
    """Answer ``symbol``'s instrument lookup with a record that has no tradable chain."""
    no_chain = instrument_page(symbol)
    no_chain["results"][0]["tradable_chain_id"] = None
    answer_instrument(http, symbol, json=no_chain)


@pytest.mark.parametrize("name", FINDERS)
def test_a_ticker_without_a_tradable_chain_is_marked_between_the_others(
    client: Client, http: HttpMock, name: str
):
    filters = FINDERS[name][2]
    aapl = [option(0), option(1)]
    tsla = [option(2, "TSLA"), option(3, "TSLA")]
    asked = [record["id"] for record in aapl + tsla]
    answer_instrument(http)
    answer_search(http, page(*aapl), **filters)
    answer_chainless(http, "MSFT")
    answer_instrument(http, "TSLA")
    answer_search(http, page(*tsla), "TSLA", **filters)
    # Entries in reverse order, each with its own ask, so a quote paired with another
    # ticker's option shows.
    answer_market_data(
        http,
        asked,
        json=batch(*(entry(i, ask_price=f"{n}.00") for n, i in reversed(list(enumerate(asked))))),
    )

    results = find(client, name, ["AAPL", "msft ", "TSLA"])

    assert ids_of(results) == [asked[0], asked[1], None, asked[2], asked[3]]
    assert results[2] == NoTradableChain("MSFT")
    quoted = [r for r in results if isinstance(r, QuotedOption)]
    assert [r.quote.instrument_id if r.quote else None for r in quoted] == asked
    assert [str(r.quote.ask_price) if r.quote else None for r in quoted] == [
        "0.00",
        "1.00",
        "2.00",
        "3.00",
    ]
    assert market_data_requests(http) == [[instrument_url(i) for i in asked]]
    assert search_request("MSFT", **filters) not in sent(http)


@pytest.mark.parametrize("name", FINDERS)
def test_an_unknown_and_a_chainless_ticker_each_keep_their_place(
    client: Client, http: HttpMock, name: str
):
    filters = FINDERS[name][2]
    aapl, tsla = option(0), option(1, "TSLA")
    answer_instrument(http)
    answer_search(http, page(aapl), **filters)
    answer_instrument(http, "ZZZZ", json=page())
    answer_chainless(http, "MSFT")
    answer_instrument(http, "TSLA")
    answer_search(http, page(tsla), "TSLA", **filters)
    answer_market_data(http, [aapl["id"], tsla["id"]])

    results = find(client, name, ["AAPL", "ZZZZ", "MSFT", "TSLA"])

    assert ids_of(results) == [aapl["id"], None, None, tsla["id"]]
    assert results[1:3] == [UnknownSymbol("ZZZZ"), NoTradableChain("MSFT")]


@pytest.mark.parametrize("name", FINDERS)
def test_a_lone_chainless_ticker_gives_its_marker_and_no_market_data_request(
    client: Client, http: HttpMock, name: str
):
    answer_chainless(http, "MSFT")

    results = find(client, name, "MSFT")

    assert results == [NoTradableChain("MSFT")]
    assert sent(http) == [instrument_request("MSFT")]


def test_a_failed_later_search_page_fails_the_whole_call(client: Client, http: HttpMock):
    link = f"{OPTION_INSTRUMENTS}?cursor=c2"
    answer_instrument(http)
    answer_search(http, page(option(0), link=link), **STRIKE)
    http.get(link, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError):
        client.find_options_by_strike("AAPL", "122.5555")

    assert market_data_requests(http) == []


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"json": batch()}, OptionNotFoundError),
        ({"json": batch(None, None)}, OptionNotFoundError),
    ],
    ids=["500", "missing", "null-with-one-entry-too-many"],
)
def test_a_failed_or_incomplete_batch_fails_the_whole_call(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    found = option(0)
    answer_instrument(http)
    answer_search(http, page(found), **STRIKE)
    answer_market_data(http, [found["id"]], **reply)

    with pytest.raises(error) as raised:
        client.find_options_by_strike("AAPL", "122.5555")

    if isinstance(raised.value, OptionNotFoundError):
        assert raised.value.option_id == found["id"]


# An option Robinhood has no market data for yet: a null entry in its place


@pytest.mark.parametrize("name", TYPED_FINDERS)
def test_the_only_option_with_a_null_entry_comes_back_with_no_quote(
    client: Client, http: HttpMock, name: str
):
    found = option(0)
    answer_instrument(http)
    answer_search(http, page(found), **FINDERS[name][2])
    answer_market_data(http, [found["id"]], json=batch(None))

    [result] = find(client, name, "AAPL")

    assert isinstance(result, QuotedOption)
    assert result.option.id == found["id"]
    assert result.quote is None
    assert dict(result.raw) == {"option": found, "quote": None}


@pytest.mark.parametrize("name", TYPED_FINDERS)
def test_an_option_with_a_null_entry_in_a_batch_leaves_the_others_their_quotes(
    client: Client, http: HttpMock, name: str
):
    first, unquoted, last = option(0), option(1), option(2)
    answer_instrument(http)
    answer_search(http, page(first, unquoted, last), **FINDERS[name][2])
    answer_market_data(
        http,
        [first["id"], unquoted["id"], last["id"]],
        json=batch(entry(first["id"], ask_price="1.00"), None, entry(last["id"], ask_price="3.00")),
    )

    results = find(client, name, "AAPL")

    assert ids_of(results) == [first["id"], unquoted["id"], last["id"]]
    assert [str(getattr(r.quote, "ask_price", None)) for r in results] == ["1.00", "None", "3.00"]
    assert results[1].quote is None


# Each refused call, as (finder, arguments after the ticker, keywords), and its refusal.
REFUSALS: list[tuple[tuple[str, tuple[Any, ...], dict[str, Any]], tuple[type[Exception], str]]] = [
    (("find_options_by_strike", (122.5,), {}), (TypeError, "strike_price")),
    (("find_options_by_strike", (True,), {}), (TypeError, "strike_price")),
    (("find_options_by_strike", ("abc",), {}), (ValueError, "strike_price")),
    (
        ("find_options_by_strike", ("122.5",), {"option_type": "both"}),
        (ValueError, "option_type"),
    ),
    (("find_options_by_expiration", ("2026-1-2",), {}), (ValueError, "expiration_date")),
    (("find_options_by_expiration", (None,), {}), (TypeError, "expiration_date")),
    (("find_options_by_strike", (None,), {}), (TypeError, "strike_price")),
    (
        ("find_options_by_expiration_and_strike", ("2026-01-02", 122.5), {}),
        (TypeError, "strike_price"),
    ),
    (
        ("find_options_by_expiration", (AT_NINE_THIRTY,), {}),
        (
            TypeError,
            r"^find_options_by_expiration\(\): "
            r"expiration_date must be a datetime\.date or a str .*not datetime",
        ),
    ),
    (
        ("find_options_by_expiration_and_strike", ("2026-1-2", "122.5555"), {}),
        (ValueError, "expiration_date"),
    ),
    (
        ("find_options_by_expiration_and_strike", (AT_NINE_THIRTY, "122.5555"), {}),
        (
            TypeError,
            r"^find_options_by_expiration_and_strike\(\): "
            r"expiration_date must be a datetime\.date or a str .*not datetime",
        ),
    ),
    (
        ("find_options_by_specific_profitability", (), {"expiration_date": "2026-1-2"}),
        (ValueError, "expiration_date"),
    ),
    (
        ("find_options_by_specific_profitability", (), {"expiration_date": AT_NINE_THIRTY}),
        (
            TypeError,
            r"^find_options_by_specific_profitability\(\): "
            r"expiration_date must be a datetime\.date or a str .*not datetime",
        ),
    ),
]


@pytest.mark.parametrize(
    ("call", "refusal"),
    REFUSALS,
    ids=[
        "float",
        "bool",
        "abc",
        "both",
        "short-date",
        "none-date",
        "none-strike",
        "float-both",
        "datetime",
        "and-strike-short-date",
        "and-strike-datetime",
        "profitability-short-date",
        "profitability-datetime",
    ],
)
def test_a_refused_input_raises_before_any_request(
    client: Client,
    http: HttpMock,
    call: tuple[str, tuple[Any, ...], dict[str, Any]],
    refusal: tuple[type[Exception], str],
):
    name, args, kwargs = call
    error, argument = refusal

    with pytest.raises(error, match=argument):
        getattr(client, name)("AAPL", *args, **kwargs)

    assert http.calls == []


@pytest.mark.parametrize("name", FINDERS)
def test_a_blank_ticker_is_refused_before_any_request(client: Client, http: HttpMock, name: str):
    with pytest.raises(ValueError, match="input_symbols"):
        find(client, name, ["AAPL", " "])

    assert http.calls == []


# A kept option the market data can't be asked for


@pytest.mark.parametrize("name", FINDERS)
def test_a_kept_option_without_an_id_raises_with_no_market_data_request(
    client: Client, http: HttpMock, name: str
):
    no_id = option(0)
    del no_id["id"]
    answer_instrument(http)
    answer_search(http, page(no_id), **FINDERS[name][2])

    with pytest.raises(IncompleteResponseError) as raised:
        find(client, name, "AAPL")

    assert (raised.value.field, raised.value.subject) == ("id", "AAPL")
    assert market_data_requests(http) == []


def test_a_dropped_option_without_an_id_is_not_an_error(client: Client, http: HttpMock):
    other_date = option(1, expiration_date="2026-01-09")
    del other_date["id"]
    answer_instrument(http)
    answer_search(http, page(other_date), **DATE)

    assert client.find_options_by_expiration("AAPL", "2026-01-02") == []


# Login guard


@pytest.mark.parametrize("name", FINDERS)
def test_a_client_not_logged_in_is_refused_before_any_request(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError, match=name):
        find(logged_out_client, name, "AAPL")

    assert http.calls == []


def test_market_data_is_matched_by_option_not_position(client: Client, http: HttpMock):
    first, second = option(0), option(1)
    answer_instrument(http)
    answer_search(http, page(first, second), **STRIKE)
    answer_market_data(
        http,
        [first["id"], second["id"]],
        json=batch(entry(second["id"], ask_price="2.00"), entry(first["id"], ask_price="1.00")),
    )

    results = client.find_options_by_strike("AAPL", "122.5555")

    quoted = [r for r in results if isinstance(r, QuotedOption)]
    assert [(r.option.id, str(getattr(r.quote, "ask_price", None))) for r in quoted] == [
        (first["id"], "1.00"),
        (second["id"], "2.00"),
    ]
