"""The one-symbol reads on both clients: ratings, events, earnings, news and splits.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    Client,
    Earnings,
    EarningsCall,
    EarningsEps,
    EarningsReport,
    IncompleteResponseError,
    NewsArticle,
    OptionEvent,
    Rating,
    RatingOverview,
    RatingSummary,
    RequestRefusedError,
    Split,
    UnexpectedResponseError,
    UnknownSymbolError,
)
from greenrobin_stocks._models.base import UnreadableFieldError
from tests.conftest import HttpMock
from tests.market_data.company.fixtures import (
    AAPL_ID,
    AAPL_URL,
    EARNINGS,
    EMPTY_PAGE,
    EVENTS,
    MSFT_ID,
    Request,
    answer_instrument,
    event,
    instrument_page,
    load,
    lookup_request,
    news_url,
    page,
    ratings_url,
    sent,
    splits_url,
)

pytestmark = pytest.mark.unit

UTC = datetime.UTC
STAMP = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
DAY = datetime.date(2026, 1, 2)
ONE_SYMBOL = ("get_ratings", "get_events", "get_earnings", "get_news", "get_splits")
BY_ID = ("get_ratings", "get_events", "get_splits")


def call(client: Client, method: str, *args: object) -> Any:
    return getattr(client, method)(*args)


def events_request(instrument_id: str = AAPL_ID) -> Request:
    return ("GET", EVENTS, {"equity_instrument_id": instrument_id})


def earnings_request(symbol: str = "AAPL") -> Request:
    return ("GET", EARNINGS, {"symbol": symbol})


def answer_events(http: HttpMock, **reply: Any) -> None:
    http.get(EVENTS, query={"equity_instrument_id": AAPL_ID}, **reply)


def answer_earnings(http: HttpMock, symbol: str = "AAPL", **reply: Any) -> None:
    http.get(EARNINGS, query={"symbol": symbol}, **reply)


def answer_read(http: HttpMock, method: str, **reply: Any) -> None:
    """Answer the read of ``method`` for AAPL, its lookup first where it has one."""
    if method in BY_ID:
        answer_instrument(http)
    if method == "get_ratings":
        http.get(ratings_url(), **reply)
    elif method == "get_events":
        answer_events(http, **reply)
    elif method == "get_splits":
        http.get(splits_url(), **reply)
    elif method == "get_earnings":
        answer_earnings(http, **reply)
    else:
        http.get(news_url(), **reply)


READ_REQUESTS: dict[str, list[Request]] = {
    "get_ratings": [lookup_request(), ("GET", ratings_url(), {})],
    "get_events": [lookup_request(), events_request()],
    "get_splits": [lookup_request(), ("GET", splits_url(), {})],
    "get_earnings": [earnings_request()],
    "get_news": [("GET", news_url(), {})],
}
SUCCESS: dict[str, Callable[[], Any]] = {
    "get_ratings": lambda: load("get_ratings", 2),
    "get_events": lambda: page(event()),
    "get_splits": lambda: load("get_splits", 2),
    "get_earnings": lambda: load("get_earnings"),
    "get_news": lambda: load("get_news"),
}


# Ratings


def test_ratings_read_the_lookup_then_the_ratings_as_one_model(client: Client, http: HttpMock):
    answer = load("get_ratings", 2)
    answer_read(http, "get_ratings", json=answer)

    overview = client.get_ratings("aapl")

    assert isinstance(overview, RatingOverview)
    assert overview.raw == answer
    summary = overview.summary
    assert isinstance(summary, RatingSummary)
    counts = (summary.num_buy_ratings, summary.num_hold_ratings, summary.num_sell_ratings)
    assert counts == (1, 1, 1)
    assert all(type(count) is int for count in counts)
    target = Decimal("122.5555")
    assert (
        summary.high_price_target,
        summary.low_price_target,
        summary.mean_price_target,
    ) == (target,) * 3
    assert overview.ratings is not None
    assert len(overview.ratings) == 6
    first = overview.ratings[0]
    assert isinstance(first, Rating)
    assert (first.published_at, first.type) == (STAMP, "sell")
    assert type(first.text) is str
    assert first.text == answer["ratings"][0]["text"]
    assert overview.instrument_id == AAPL_ID
    assert overview.ratings_published_at == STAMP
    assert sent(http) == READ_REQUESTS["get_ratings"]


def test_ratings_with_no_rating_read_an_empty_list(client: Client, http: HttpMock):
    answer = load("get_ratings", 2)
    answer["ratings"] = []
    answer_read(http, "get_ratings", json=answer)

    assert client.get_ratings("AAPL").ratings == []


# Events


def test_an_empty_events_answer_is_an_empty_list(client: Client, http: HttpMock):
    answer_read(http, "get_events", json=load("get_events", 2))

    assert client.get_events("aapl") == []
    assert sent(http) == READ_REQUESTS["get_events"]


def test_an_event_reads_as_a_model_with_its_kinds(client: Client, http: HttpMock):
    payload = event()
    answer_read(http, "get_events", json=page(payload))

    [found] = client.get_events("AAPL")

    assert isinstance(found, OptionEvent)
    assert found.quantity == Decimal("1.0000")
    assert found.total_cash_amount == Decimal("12255.5500")
    assert found.underlying_price == Decimal("122.5555")
    assert found.event_date == DAY
    assert found.created_at == datetime.datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC)
    assert found.updated_at == STAMP
    assert (found.type, found.state, found.direction) == ("assignment", "confirmed", "credit")
    assert found.id == payload["id"]
    assert found.chain_id == payload["chain_id"]
    assert (found.account, found.option, found.position) == (
        payload["account"],
        payload["option"],
        payload["position"],
    )
    assert found.raw["cash_component"] is None
    assert found.raw["equity_components"] == payload["equity_components"]


# Earnings


def test_earnings_read_one_request_as_models_with_their_kinds(client: Client, http: HttpMock):
    answer = load("get_earnings")
    answer_read(http, "get_earnings", json=answer)

    found = client.get_earnings("aapl")

    assert len(found) == len(answer["results"])
    first = found[0]
    assert isinstance(first, Earnings)
    assert first.raw == answer["results"][0]
    assert (first.symbol, first.instrument) == ("AAPL", AAPL_URL)
    assert (first.year, first.quarter) == (1, 1)
    assert type(first.year) is int
    assert isinstance(first.eps, EarningsEps)
    assert (first.eps.estimate, first.eps.actual) == (Decimal("1.555555"), Decimal("1.555555"))
    assert isinstance(first.report, EarningsReport)
    assert (first.report.date, first.report.time) == (DAY, STAMP)
    assert (first.report.timing, first.report.verified) == ("xx", True)
    assert isinstance(first.call, EarningsCall)
    assert first.call.datetime == STAMP
    assert first.call.broadcast_url is None
    assert first.call.replay_url == answer["results"][0]["call"]["replay_url"]
    # The copy's last record has no result yet: its ``actual`` is null.
    last = found[-1]
    assert last.eps is not None
    assert last.eps.actual is None
    assert sent(http) == READ_REQUESTS["get_earnings"]


@pytest.mark.parametrize(
    "answer",
    [[], {"next": None}, {"results": {}}],
    ids=["list", "no-results", "results-not-a-list"],
)
def test_an_earnings_answer_of_another_shape_raises(client: Client, http: HttpMock, answer: Any):
    answer_earnings(http, json=answer)

    with pytest.raises(UnexpectedResponseError):
        client.get_earnings("AAPL")

    assert len(http.calls) == 1


def test_an_empty_next_on_earnings_is_no_further_page(client: Client, http: HttpMock):
    answer = load("get_earnings")
    answer["next"] = ""
    answer_earnings(http, json=answer)

    assert len(client.get_earnings("AAPL")) == len(answer["results"])


# News


def test_news_read_one_request_as_models_with_their_kinds(client: Client, http: HttpMock):
    answer = load("get_news")
    answer_read(http, "get_news", json=answer)

    found = client.get_news("aapl")

    assert len(found) == len(answer["results"])
    first = found[0]
    record = answer["results"][0]
    assert isinstance(first, NewsArticle)
    assert first.raw == record
    assert first.num_clicks == 1
    assert type(first.num_clicks) is int
    assert first.published_at == STAMP
    assert first.related_instruments == record["related_instruments"]
    assert first.uuid == record["uuid"]
    assert first.currency_id == record["currency_id"]
    assert (first.title, first.source, first.url) == (
        record["title"],
        record["source"],
        record["url"],
    )
    assert (first.api_source, first.author, first.summary, first.updated_at) == (None,) * 4
    assert sent(http) == READ_REQUESTS["get_news"]


def test_a_related_instrument_that_isnt_an_id_raises_naming_the_field(
    client: Client, http: HttpMock
):
    answer = load("get_news")
    answer["results"][0]["related_instruments"] = [AAPL_ID, "xxxx"]
    http.get(news_url(), json=answer)

    with pytest.raises(UnreadableFieldError, match=r"NewsArticle\.related_instruments"):
        client.get_news("AAPL")


def test_the_news_symbol_is_one_percent_encoded_path_segment(client: Client, http: HttpMock):
    http.get(news_url("BRK%2FB"), json=load("get_news"))

    client.get_news("brk/b")

    [only] = http.calls
    assert only.request.url.raw_path == b"/midlands/news/BRK%2FB/"


@pytest.mark.parametrize("symbol", [".", " .. "])
def test_a_dot_segment_news_symbol_is_refused_before_any_request(
    client: Client, http: HttpMock, symbol: str
):
    with pytest.raises(ValueError, match=r"^symbol can't be '\.' or '\.\.'$"):
        client.get_news(symbol)

    assert http.calls == []


# Splits


def test_splits_read_the_lookup_then_the_splits_as_models(client: Client, http: HttpMock):
    answer = load("get_splits", 2)
    answer_read(http, "get_splits", json=answer)

    [found] = client.get_splits("aapl")

    assert isinstance(found, Split)
    assert found.raw == answer["results"][0]
    assert found.execution_date == DAY
    assert (found.multiplier, found.divisor) == (Decimal("1.55555555"), Decimal("1.55555555"))
    assert found.instrument == AAPL_URL
    assert found.url == answer["results"][0]["url"]
    assert sent(http) == READ_REQUESTS["get_splits"]


# Every page, or a raise


PAGED: dict[str, tuple[str, Callable[[], dict[str, Any]]]] = {
    "get_events": (EVENTS, event),
    "get_earnings": (EARNINGS, lambda: load("get_earnings")["results"][0]),
    "get_splits": (splits_url(), lambda: load("get_splits", 2)["results"][0]),
    "get_news": (news_url(), lambda: load("get_news")["results"][0]),
}
SECOND_PAGE = "https://api.robinhood.com/page-two/"


@pytest.mark.parametrize("method", list(PAGED))
def test_a_paged_read_returns_every_page(client: Client, http: HttpMock, method: str):
    _, record = PAGED[method]
    first, second = record(), record()
    second["url"] = "https://api.robinhood.com/second/"
    answer_read(http, method, json=page(first, link=SECOND_PAGE))
    http.get(SECOND_PAGE, json=page(second))

    found = call(client, method, "AAPL")

    assert [item.raw for item in found] == [first, second]
    assert sent(http)[-1] == ("GET", SECOND_PAGE, {})


@pytest.mark.parametrize("method", list(PAGED))
def test_a_failing_later_page_raises(client: Client, http: HttpMock, method: str):
    _, record = PAGED[method]
    answer_read(http, method, json=page(record(), link=SECOND_PAGE))
    http.get(SECOND_PAGE, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        call(client, method, "AAPL")

    assert raised.value.status == 500


# An unknown symbol raises; an empty answer is told apart


@pytest.mark.parametrize("method", BY_ID)
def test_an_unknown_symbol_raises_after_the_lookup_alone(
    client: Client, http: HttpMock, method: str
):
    answer_instrument(http, "ZZZZ")

    with pytest.raises(UnknownSymbolError) as raised:
        call(client, method, "zzzz")

    assert raised.value.symbol == "ZZZZ"
    assert sent(http) == [lookup_request("ZZZZ")]


def instrument_page_without_an_id(symbol: str) -> dict[str, Any]:
    answer = instrument_page(symbol)
    del answer["results"][0]["id"]
    return answer


@pytest.mark.parametrize("method", BY_ID)
def test_an_instrument_without_an_id_raises_naming_the_symbol(
    client: Client, http: HttpMock, method: str
):
    answer_instrument(http, "AAPL", json=instrument_page_without_an_id("AAPL"))

    with pytest.raises(IncompleteResponseError) as raised:
        call(client, method, "AAPL")

    assert (raised.value.field, raised.value.subject) == ("id", "AAPL")
    assert sent(http) == [lookup_request("AAPL")]


def empty_answer(http: HttpMock, method: str, symbol: str) -> Request:
    if method == "get_earnings":
        answer_earnings(http, symbol, json={"results": []})
        return earnings_request(symbol)
    http.get(news_url(symbol), json=EMPTY_PAGE)
    return ("GET", news_url(symbol), {})


@pytest.mark.parametrize("method", ["get_earnings", "get_news"])
def test_an_empty_answer_for_an_unknown_symbol_raises_after_one_lookup(
    client: Client, http: HttpMock, method: str
):
    read = empty_answer(http, method, "ZZZZ")
    answer_instrument(http, "ZZZZ")

    with pytest.raises(UnknownSymbolError) as raised:
        call(client, method, "ZZZZ")

    assert raised.value.symbol == "ZZZZ"
    assert sent(http) == [read, lookup_request("ZZZZ")]


@pytest.mark.parametrize("method", ["get_earnings", "get_news"])
def test_an_empty_answer_for_a_known_stock_is_empty_after_one_lookup(
    client: Client, http: HttpMock, method: str
):
    read = empty_answer(http, method, "AAPL")
    answer_instrument(http, "AAPL")

    assert call(client, method, "AAPL") == []
    assert sent(http) == [read, lookup_request("AAPL")]


@pytest.mark.parametrize("method", ["get_earnings", "get_news"])
def test_the_empty_answers_lookup_needs_no_instrument_id(
    client: Client, http: HttpMock, method: str
):
    read = empty_answer(http, method, "AAPL")
    answer_instrument(http, "AAPL", json=instrument_page_without_an_id("AAPL"))

    assert call(client, method, "AAPL") == []
    assert sent(http) == [read, lookup_request("AAPL")]


# The symbol's rules


@pytest.mark.parametrize("method", ONE_SYMBOL)
@pytest.mark.parametrize(
    "case",
    [
        (5, TypeError, "symbol must be a str, not int"),
        ("  ", ValueError, "symbol is empty after trimming"),
    ],
    ids=["not-a-str", "blank"],
)
def test_a_bad_symbol_raises_before_any_request(
    client: Client, http: HttpMock, method: str, case: tuple[object, type[Exception], str]
):
    symbol, error, message = case
    with pytest.raises(error) as raised:
        call(client, method, symbol)

    assert str(raised.value) == message
    assert http.calls == []


@pytest.mark.parametrize("method", ONE_SYMBOL)
def test_the_symbol_is_sent_trimmed_and_upper_cased(client: Client, http: HttpMock, method: str):
    answer_read(http, method, json=SUCCESS[method]())

    call(client, method, " aapl ")

    assert sent(http) == READ_REQUESTS[method]


# A failure at any request of a call raises the request path's exception


FAILURES: list[tuple[dict[str, Any], type[Exception]]] = [
    ({"status": 500, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"status": 404, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"status": 400, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"body": httpx2.ReadTimeout("synthetic")}, greenrobin_stocks.RequestTimeoutError),
    ({"body": "not json"}, greenrobin_stocks.UnexpectedResponseError),
]
FAILURE_IDS = ["500", "404", "400", "timeout", "not-json"]


@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
@pytest.mark.parametrize("method", ONE_SYMBOL)
def test_a_failing_read_raises(
    client: Client, http: HttpMock, method: str, reply: dict[str, Any], error: type[Exception]
):
    answer_read(http, method, **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly
        call(client, method, "AAPL")

    assert type(raised.value) is error


@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
@pytest.mark.parametrize("method", ONE_SYMBOL)
def test_a_failing_lookup_raises(
    client: Client, http: HttpMock, method: str, reply: dict[str, Any], error: type[Exception]
):
    if method not in BY_ID:
        empty_answer(http, method, "AAPL")
    answer_instrument(http, **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly
        call(client, method, "AAPL")

    assert type(raised.value) is error
    assert sent(http)[-1] == lookup_request()


# Nothing remembered


@pytest.mark.parametrize("method", ONE_SYMBOL)
def test_a_repeated_call_sends_its_requests_again(client: Client, http: HttpMock, method: str):
    answer_read(http, method, json=SUCCESS[method]())
    answer_read(http, method, status=500, json={"detail": "x"})
    answer_read(http, method, json=SUCCESS[method]())

    first = call(client, method, "AAPL")
    with pytest.raises(RequestRefusedError):
        call(client, method, "AAPL")
    again = call(client, method, "AAPL")

    assert sent(http) == READ_REQUESTS[method] * 3
    assert first is not again


def test_a_second_symbol_reads_its_own_instrument(client: Client, http: HttpMock):
    answer_instrument(http, "MSFT")
    http.get(splits_url(MSFT_ID), json=EMPTY_PAGE)

    assert client.get_splits("MSFT") == []
    assert sent(http) == [lookup_request("MSFT"), ("GET", splits_url(MSFT_ID), {})]
