"""The hours reads on both clients: the hours model, the lookup and the links it follows.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent. Where two
requests of one case would go to the same URL (every copied hours answer's
``next_open_hours`` names the copied date), the case points the link at another synthetic
date, so the count and order assertions can't pass by accident.
"""

import ast
import datetime
import inspect
import logging
import re
from typing import Any, NamedTuple

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    EquityOptionsExtendedHours,
    IncompleteResponseError,
    IndexOptionsExtendedHours,
    MarketHours,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnknownMarketError,
    UnreadableFieldError,
)
from greenrobin_stocks._market_data._markets import reads
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.market_data.markets.fixtures import (
    API,
    CURSOR,
    MARKETS,
    MARKETS_PAGE_2,
    Request,
    hours,
    hours_url,
    load,
    market,
    markets_page,
    page,
    sent,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

UTC = datetime.UTC
COPIED_TIME = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
# Synthetic dates, so each followed link is a URL no earlier request of the case used.
NEXT_DATE = "2026-01-05"
LATER_DATE = "2026-01-06"

BOOLEANS = (
    "is_open",
    "fx_is_open",
    "fx_is_open_holiday_inclusive",
    "fx_is_open_weekend_inclusive",
    "is_twenty_four_seven_open",
)
TIMESTAMPS = (
    "opens_at",
    "closes_at",
    "late_option_closes_at",
    "extended_opens_at",
    "extended_closes_at",
    "all_day_opens_at",
    "all_day_closes_at",
    "index_option_0dte_closes_at",
    "index_option_non_0dte_closes_at",
    "fx_opens_at",
    "fx_closes_at",
    "twenty_four_seven_opens_at",
    "twenty_four_seven_closes_at",
)
LINKS = (
    "previous_open_hours",
    "next_open_hours",
    "previous_twenty_four_seven_market_hours",
    "next_twenty_four_seven_market_hours",
)
INDEX_TIMES = ("curb_opens_at", "curb_closes_at", "overnight_opens_at", "overnight_closes_at")
EQUITY_TIMES = ("pre_market_opens_at", "pre_market_closes_at", "curb_opens_at", "curb_closes_at")

FIRST_PAGE: Request = ("GET", MARKETS, {})
SECOND_PAGE: Request = ("GET", MARKETS, CURSOR)
# Refused links, each named on the XNYS hours of the next open day.
REFUSED_LINKS = [
    pytest.param(f"http://api.robinhood.com/markets/XNYS/hours/{NEXT_DATE}/", id="http"),
    pytest.param(f"https://example.com/markets/XNYS/hours/{NEXT_DATE}/", id="foreign-host"),
    pytest.param(
        f"https://api.robinhood.com@example.com/markets/XNYS/hours/{NEXT_DATE}/",
        id="userinfo-host",
    ),
    # httpx2.URL refuses a port that isn't digits (InvalidURL); the host is Robinhood's, so
    # only the parse check refuses it.
    pytest.param(f"https://api.robinhood.com:abc/markets/XNYS/hours/{NEXT_DATE}/", id="unparsable"),
]
MISSING_LINKS = [
    pytest.param(None, id="absent"),
    pytest.param("null", id="null"),
    pytest.param("", id="empty"),
]


def get(path: str) -> Request:
    return ("GET", path, {})


def answer_list(
    http: HttpMock, pages: int, *, records: list[dict[str, Any]] | None = None
) -> list[Request]:
    """Answer the markets list in one or two pages; return the requests it takes."""
    results = markets_page()["results"] if records is None else records
    if pages == 1:
        http.get(MARKETS, query={}, json=page(*results))
        return [FIRST_PAGE]
    half = len(results) // 2
    http.get(MARKETS, query={}, json=page(*results[:half], link=MARKETS_PAGE_2))
    http.get(MARKETS_PAGE_2, json=page(*results[half:]))
    return [FIRST_PAGE, SECOND_PAGE]


def without(record: dict[str, Any], field: str, value: str | None) -> dict[str, Any]:
    """``record`` with ``field`` removed (``None``), set to JSON null (``"null"``) or ``value``."""
    if value is None:
        del record[field]
    else:
        record[field] = None if value == "null" else value
    return record


def assert_copied_hours(answer: MarketHours, raw: dict[str, Any]) -> None:
    """The copied hours answer read with every declared field's kind."""
    assert type(answer) is MarketHours
    assert answer.raw == raw
    assert answer.date == datetime.date(2026, 1, 2)
    for field in BOOLEANS:
        assert getattr(answer, field) is True, field
    for field in TIMESTAMPS:
        assert getattr(answer, field) == COPIED_TIME, field
    for field in LINKS:
        assert getattr(answer, field) == raw[field], field
    index = answer.index_options_extended_hours
    equity = answer.equity_options_extended_hours
    assert type(index) is IndexOptionsExtendedHours
    assert type(equity) is EquityOptionsExtendedHours
    assert index.raw == raw["index_options_extended_hours"]
    assert equity.raw == raw["equity_options_extended_hours"]
    for field in INDEX_TIMES:
        assert getattr(index, field) == COPIED_TIME, field
    for field in EQUITY_TIMES:
        assert getattr(equity, field) == COPIED_TIME, field
    assert answer.fx_next_open_hours == COPIED_TIME


def test_the_hours_on_a_date_read_every_field_with_its_kind(client: Client, http: HttpMock):
    fixture = load("get_market_hours")
    http.get(hours_url("XNAS"), json=fixture)

    answer = client.get_market_hours("xnas", "2026-01-02")

    assert_copied_hours(answer, fixture)
    assert sent(http) == [get(hours_url("XNAS"))]


# The next currency session, and a key the model doesn't declare


@pytest.mark.parametrize("empty", [None, "", ...], ids=["null", "empty", "absent"])
def test_the_next_currency_session_reads_none_when_absent_null_or_empty(empty: object):
    fixture = hours()
    del fixture["fx_next_open_hours"]
    if empty is not ...:
        fixture["fx_next_open_hours"] = empty

    assert build(MarketHours, fixture).fx_next_open_hours is None


def test_a_key_the_hours_dont_declare_stays_in_raw():
    fixture = hours()
    fixture["synthetic_undeclared"] = "synthetic"

    answer = build(MarketHours, fixture)

    assert answer.raw["synthetic_undeclared"] == "synthetic"
    assert not hasattr(answer, "synthetic_undeclared")


def test_null_and_absent_times_read_absent(client: Client, http: HttpMock):
    fixture = hours()
    fixture["opens_at"] = None
    del fixture["closes_at"]
    fixture["extended_opens_at"] = ""
    fixture["is_open"] = False
    fixture["index_options_extended_hours"] = None
    del fixture["equity_options_extended_hours"]
    fixture["fx_next_open_hours"] = None
    http.get(hours_url("XNAS"), json=fixture)

    answer = client.get_market_hours("XNAS", "2026-01-02")

    assert answer.opens_at is None
    assert answer.closes_at is None
    assert answer.extended_opens_at is None
    assert answer.is_open is False
    assert answer.index_options_extended_hours is None
    assert answer.equity_options_extended_hours is None
    assert answer.fx_next_open_hours is None
    assert answer.late_option_closes_at == COPIED_TIME


def test_null_times_in_a_followed_answer_read_absent(client: Client, http: HttpMock):
    answer_list(http, 1)
    closed = hours()
    for field in TIMESTAMPS:
        closed[field] = None
    http.get(hours_url("XNYS"), json=closed)

    answer = client.get_market_today_hours("XNYS")

    assert all(getattr(answer, field) is None for field in TIMESTAMPS)


# A failure on the dated reads reaches the caller


FAILURES = [
    pytest.param({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"),
    pytest.param({"status": 404, "json": {"detail": "Not found."}}, RequestRefusedError, id="404"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    pytest.param({"body": "<html>not json</html>"}, UnexpectedResponseError, id="not-json"),
]


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failure_on_the_dated_hours_raises_the_request_paths_error(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    http.get(hours_url("XNYZ"), **reply)

    with pytest.raises(error) as raised:
        client.get_market_hours("XNYZ", "2026-01-02")

    assert type(raised.value) is error
    assert sent(http) == [get(hours_url("XNYZ"))]


def test_a_404_on_the_dated_hours_carries_its_status_and_body(client: Client, http: HttpMock):
    http.get(hours_url("XNYZ"), status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_market_hours("XNYZ", "2026-01-02")

    assert raised.value.status == 404
    assert raised.value.body == {"detail": "Not found."}


@pytest.mark.parametrize(("reply", "error"), FAILURES)
@pytest.mark.parametrize("position", ["hours", "followed-link"])
def test_a_failure_on_the_after_date_read_raises_at_either_request(
    client: Client, http: HttpMock, position: str, reply: dict[str, Any], error: type[Exception]
):
    if position == "hours":
        http.get(hours_url("XNAS"), **reply)
        expected = [get(hours_url("XNAS"))]
    else:
        http.get(hours_url("XNAS"), json=hours(next_open=hours_url("XNAS", NEXT_DATE)))
        http.get(hours_url("XNAS", NEXT_DATE), **reply)
        expected = [get(hours_url("XNAS")), get(hours_url("XNAS", NEXT_DATE))]

    with pytest.raises(error) as raised:
        client.get_market_next_open_hours_after_date("XNAS", "2026-01-02")

    assert type(raised.value) is error
    assert sent(http) == expected


# Today's hours, the matching market's link followed


@pytest.mark.parametrize("pages", [1, 2])
def test_todays_hours_follow_the_matching_markets_link(client: Client, http: HttpMock, pages: int):
    listed = answer_list(http, pages)
    fixture = load("get_market_today_hours", 2)
    http.get(hours_url("XNYS"), json=fixture)

    answer = client.get_market_today_hours(" xnys ")

    assert_copied_hours(answer, fixture)
    assert sent(http) == [*listed, get(hours_url("XNYS"))]


def test_todays_hours_of_a_market_on_a_later_page(client: Client, http: HttpMock):
    listed = answer_list(http, 2)
    http.get(hours_url("XCBO"), json=hours())

    answer = client.get_market_today_hours("XCBO")

    assert type(answer) is MarketHours
    assert sent(http) == [*listed, get(hours_url("XCBO"))]


def test_the_listed_mic_is_matched_without_regard_to_case_or_spaces(client: Client, http: HttpMock):
    records = markets_page()["results"]
    records[1]["mic"] = " xnas "
    answer_list(http, 1, records=records)
    http.get(hours_url("XNAS"), json=hours())

    client.get_market_today_hours("XNAS")

    assert sent(http)[-1] == get(hours_url("XNAS"))


def test_the_first_matching_market_in_robinhoods_order_is_followed(client: Client, http: HttpMock):
    duplicate = market("XNAS")
    duplicate["todays_hours"] = hours_url("XNAS", LATER_DATE)
    records = [market("XNYS"), market("XNAS"), duplicate]
    answer_list(http, 1, records=records)
    http.get(hours_url("XNAS"), json=hours())

    client.get_market_today_hours("XNAS")

    assert sent(http) == [FIRST_PAGE, get(hours_url("XNAS"))]


def test_a_record_without_a_mic_never_matches(client: Client, http: HttpMock):
    nameless = market("XNYS")
    nameless["mic"] = None
    answer_list(http, 1, records=[nameless, market("XNAS")])
    http.get(hours_url("XNYS"), json=hours())

    with pytest.raises(UnknownMarketError):
        client.get_market_today_hours("XNYS")
    assert sent(http) == [FIRST_PAGE]


def around_xnys(record: dict[str, Any], position: str) -> list[dict[str, Any]]:
    """``record`` listed before or after the XNYS record."""
    return [record, market("XNYS")] if position == "before" else [market("XNYS"), record]


# Only the matching market is read into a model

MALFORMED_FIELDS = [
    pytest.param("todays_hours", 5, id="todays_hours-number"),
    pytest.param("url", ["synthetic"], id="url-list"),
    pytest.param("name", {"synthetic": 1}, id="name-object"),
]


@pytest.mark.parametrize("method", ["get_market_today_hours", "get_market_next_open_hours"])
@pytest.mark.parametrize("position", ["before", "after"])
@pytest.mark.parametrize(("field", "value"), MALFORMED_FIELDS)
def test_another_markets_malformed_field_doesnt_stop_the_lookup(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, method: str, position: str, field: str, value: object
):
    malformed = market("XNAS")
    malformed[field] = value
    answer_list(http, 1, records=around_xnys(malformed, position))
    http.get(hours_url("XNYS"), json=hours(next_open=hours_url("XNYS", NEXT_DATE)))
    http.get(hours_url("XNYS", NEXT_DATE), json=hours())
    expected = [FIRST_PAGE, get(hours_url("XNYS"))]
    if method == "get_market_next_open_hours":
        expected.append(get(hours_url("XNYS", NEXT_DATE)))

    answer = getattr(client, method)("XNYS")

    assert type(answer) is MarketHours
    assert sent(http) == expected


@pytest.mark.parametrize(("field", "value"), MALFORMED_FIELDS)
def test_the_matching_markets_malformed_field_raises_with_no_hours_request(
    client: Client, http: HttpMock, field: str, value: object
):
    malformed = market("XNYS")
    malformed[field] = value
    answer_list(http, 1, records=[market("XNAS"), malformed])
    http.get(hours_url("XNYS"), json=hours())

    with pytest.raises(
        UnreadableFieldError,
        match=rf"^Market\.{field}: expected a string; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_market_today_hours("XNYS")
    assert sent(http) == [FIRST_PAGE]


# Every listed item's MIC is read strictly, wherever it is listed

NON_STRING_MICS = [
    pytest.param(5, id="number"),
    pytest.param(True, id="boolean"),
    pytest.param(["XNYS"], id="list"),
    pytest.param({"mic": "XNYS"}, id="object"),
]
NON_OBJECT_ITEMS = [
    pytest.param("XNAS", id="string"),
    pytest.param(None, id="null"),
    pytest.param(["XNAS"], id="list"),
]


@pytest.mark.parametrize("position", ["before", "after"])
@pytest.mark.parametrize("mic", NON_STRING_MICS)
def test_a_mic_that_isnt_a_string_raises_wherever_it_is_listed(
    client: Client, http: HttpMock, position: str, mic: object
):
    unreadable = market("XNAS")
    unreadable["mic"] = mic
    answer_list(http, 1, records=around_xnys(unreadable, position))
    http.get(hours_url("XNYS"), json=hours())

    with pytest.raises(
        UnreadableFieldError, match=rf"^Market\.mic: expected a string; {re.escape(ANSWER_CLAUSE)}$"
    ):
        client.get_market_today_hours("XNYS")
    assert sent(http) == [FIRST_PAGE]


@pytest.mark.parametrize("position", ["before", "after"])
@pytest.mark.parametrize("item", NON_OBJECT_ITEMS)
def test_a_listed_item_that_isnt_an_object_raises_wherever_it_is_listed(
    client: Client, http: HttpMock, position: str, item: object
):
    records: list[Any] = [item, market("XNYS")] if position == "before" else [market("XNYS"), item]
    answer_list(http, 1, records=records)
    http.get(hours_url("XNYS"), json=hours())

    with pytest.raises(
        UnreadableFieldError, match=rf"^Market: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$"
    ):
        client.get_market_today_hours("XNYS")
    assert sent(http) == [FIRST_PAGE]


@pytest.mark.parametrize("method", ["get_market_today_hours", "get_market_next_open_hours"])
@pytest.mark.parametrize("pages", [1, 2])
def test_an_unknown_mic_raises_unknown_market_error_with_no_hours_request(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, method: str, pages: int
):
    caplog.set_level(logging.DEBUG)
    listed = answer_list(http, pages)

    with pytest.raises(UnknownMarketError) as raised:
        getattr(client, method)(" xnyz ")

    error = raised.value
    message = "Robinhood lists no market with the MIC 'XNYZ': get_markets lists the valid ones"
    assert error.market == "XNYZ"
    assert error.args == (message,)
    assert str(error) == message
    assert sent(http) == listed
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert [r for r in caplog.records if r.name.startswith("greenrobin_stocks._market_data")] == []


# The next open hours


@pytest.mark.parametrize("pages", [1, 2])
def test_the_next_open_hours_follow_todays_next_open_link(
    client: Client, http: HttpMock, pages: int
):
    listed = answer_list(http, pages)
    today = load("get_market_next_open_hours", 2)
    today["next_open_hours"] = hours_url("XNYS", NEXT_DATE)
    http.get(hours_url("XNYS"), json=today)
    following = load("get_market_next_open_hours", 3)
    http.get(hours_url("XNYS", NEXT_DATE), json=following)

    answer = client.get_market_next_open_hours("XNYS")

    assert_copied_hours(answer, following)
    assert sent(http) == [*listed, get(hours_url("XNYS")), get(hours_url("XNYS", NEXT_DATE))]


def test_a_followed_link_keeps_its_query(client: Client, http: HttpMock):
    answer_list(http, 1)
    linked = f"{hours_url('XNYS', NEXT_DATE)}?synthetic=1"
    http.get(hours_url("XNYS"), json=hours(next_open=linked))
    http.get(linked, json=hours())

    client.get_market_next_open_hours("XNYS")

    assert sent(http)[-1] == ("GET", hours_url("XNYS", NEXT_DATE), {"synthetic": "1"})


# A datetime.date names the day as a string does


def test_the_hours_on_a_date_given_as_a_date_are_sent_as_yyyy_mm_dd(client: Client, http: HttpMock):
    http.get(hours_url("XNAS"), json=hours())

    client.get_market_hours("XNAS", datetime.date(2026, 1, 2))

    assert sent(http) == [get(hours_url("XNAS", "2026-01-02"))]


def test_the_next_open_hours_after_a_date_given_as_a_date_are_sent_as_yyyy_mm_dd(
    client: Client, http: HttpMock
):
    http.get(hours_url("XNAS"), json=hours(next_open=hours_url("XNAS", NEXT_DATE)))
    http.get(hours_url("XNAS", NEXT_DATE), json=hours())

    client.get_market_next_open_hours_after_date("XNAS", datetime.date(2026, 1, 2))

    assert sent(http) == [
        get(hours_url("XNAS", "2026-01-02")),
        get(hours_url("XNAS", NEXT_DATE)),
    ]


def test_the_next_open_hours_after_a_date_take_two_requests(client: Client, http: HttpMock):
    on_date = load("get_market_next_open_hours_after_date", 1)
    on_date["next_open_hours"] = hours_url("XNAS", NEXT_DATE)
    http.get(hours_url("XNAS"), json=on_date)
    following = load("get_market_next_open_hours_after_date", 2)
    http.get(hours_url("XNAS", NEXT_DATE), json=following)

    answer = client.get_market_next_open_hours_after_date("XNAS", "2026-01-02")

    assert_copied_hours(answer, following)
    assert sent(http) == [get(hours_url("XNAS")), get(hours_url("XNAS", NEXT_DATE))]


def test_both_dated_reads_check_the_date_in_one_place() -> None:
    tree = ast.parse(inspect.getsource(reads))
    callers = [
        function.name
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "check_day"
    ]

    assert callers == ["_hours_on"]


# A missing or refused link raises before it is requested


class Arranged(NamedTuple):
    """A link case's requests before the link, and the answer that holds the link."""

    requests: list[Request]
    # The answer's URL as ``RequestFailedError.url`` shows it, redacted.
    answer_url: str
    record: dict[str, Any]


# The hours URL of the copied date, redacted: its date segment holds digits.
HOURS_URL_REDACTED = f"{API}/markets/XNYS/hours/{{id}}/"


def todays_link_case(http: HttpMock, link: str | None) -> Arranged:
    records = markets_page()["results"]
    records[0] = without(records[0], "todays_hours", link)
    return Arranged(answer_list(http, 1, records=records), MARKETS, records[0])


def next_open_after_list_case(http: HttpMock, link: str | None) -> Arranged:
    listed = answer_list(http, 1)
    today = without(hours(), "next_open_hours", link)
    http.get(hours_url("XNYS"), json=today)
    return Arranged([*listed, get(hours_url("XNYS"))], HOURS_URL_REDACTED, today)


def next_open_after_date_case(http: HttpMock, link: str | None) -> Arranged:
    on_date = without(hours(), "next_open_hours", link)
    http.get(hours_url("XNYS"), json=on_date)
    return Arranged([get(hours_url("XNYS"))], HOURS_URL_REDACTED, on_date)


LINK_CASES = [
    pytest.param("get_market_today_hours", (), "todays_hours", todays_link_case, id="today"),
    pytest.param(
        "get_market_next_open_hours", (), "todays_hours", todays_link_case, id="next-open-today"
    ),
    pytest.param(
        "get_market_next_open_hours",
        (),
        "next_open_hours",
        next_open_after_list_case,
        id="next-open",
    ),
    pytest.param(
        "get_market_next_open_hours_after_date",
        ("2026-01-02",),
        "next_open_hours",
        next_open_after_date_case,
        id="after-date",
    ),
]


@pytest.mark.parametrize(("method", "extra", "field", "arrange"), LINK_CASES)
@pytest.mark.parametrize("link", MISSING_LINKS)
def test_a_missing_link_raises_naming_it_before_any_request_to_it(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    method: str,
    extra: tuple[str, ...],
    field: str,
    arrange: Any,
    link: str | None,
):
    before = arrange(http, link).requests

    with pytest.raises(IncompleteResponseError) as raised:
        getattr(client, method)("xnys", *extra)

    assert (raised.value.field, raised.value.subject) == (field, "XNYS")
    assert str(raised.value) == f"Robinhood's answer for 'XNYS' has no {field}; {ANSWER_CLAUSE}"
    assert sent(http) == before


@pytest.mark.parametrize(("method", "extra", "field", "arrange"), LINK_CASES)
@pytest.mark.parametrize("link", REFUSED_LINKS)
def test_a_refused_link_raises_unexpected_response_with_nothing_sent_to_it(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    method: str,
    extra: tuple[str, ...],
    field: str,
    arrange: Any,
    link: str,
):
    arranged = arrange(http, link)
    # Answered, so only the refusal keeps the read from following it.
    http.get(link, json=hours())

    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, method)("xnys", *extra)

    error = raised.value
    assert isinstance(error, RequestFailedError)
    assert (error.method, error.url, error.status) == ("GET", arranged.answer_url, None)
    assert error.body == arranged.record
    assert f"the {field} link isn't an https URL on robinhood.com or a subdomain" in str(error)
    assert link not in str(error)
    assert "example.com" not in str(error)
    assert sent(http) == arranged.requests


# Any request of a call failing raises for the whole call


@pytest.mark.parametrize(("reply", "error"), FAILURES)
@pytest.mark.parametrize("position", ["first-page", "later-page", "todays-hours", "next-open"])
def test_a_failure_anywhere_in_the_next_open_read_raises(
    client: Client, http: HttpMock, position: str, reply: dict[str, Any], error: type[Exception]
):
    records = markets_page()["results"]
    half = len(records) // 2
    first = page(*records[:half], link=MARKETS_PAGE_2)
    second = page(*records[half:])
    today = hours(next_open=hours_url("XNYS", NEXT_DATE))
    # Each step: the URL and query it is registered with, its answer, the request it sends.
    steps: list[tuple[str, dict[str, Any], dict[str, Any], Request]] = [
        (MARKETS, {"query": {}}, {"json": first}, FIRST_PAGE),
        (MARKETS_PAGE_2, {}, {"json": second}, SECOND_PAGE),
        (hours_url("XNYS"), {}, {"json": today}, get(hours_url("XNYS"))),
        (hours_url("XNYS", NEXT_DATE), {}, {"json": hours()}, get(hours_url("XNYS", NEXT_DATE))),
    ]
    failing = ["first-page", "later-page", "todays-hours", "next-open"].index(position)
    for index, (url, match, answer, _) in enumerate(steps[: failing + 1]):
        http.get(url, **match, **(reply if index == failing else answer))

    with pytest.raises(error) as raised:
        client.get_market_next_open_hours("XNYS")

    assert type(raised.value) is error
    assert sent(http) == [request for *_, request in steps[: failing + 1]]


# Nothing remembered


def test_todays_hours_read_the_list_again_after_a_success_and_a_refusal(
    client: Client, http: HttpMock
):
    for _ in range(2):
        answer_list(http, 1)
    http.get(hours_url("XNYS"), json=hours())
    http.get(hours_url("XNYS"), status=500, json={"detail": "synthetic"})

    client.get_market_today_hours("XNYS")
    with pytest.raises(RequestRefusedError):
        client.get_market_today_hours("XNYS")

    assert sent(http) == [FIRST_PAGE, get(hours_url("XNYS"))] * 2


def test_an_unknown_market_is_looked_up_again(client: Client, http: HttpMock):
    http.get(MARKETS, query={}, json=page(market("XNYS")))
    http.get(MARKETS, query={}, json=page(market("XNYS"), market("XNAS")))
    http.get(hours_url("XNAS"), json=hours())

    with pytest.raises(UnknownMarketError):
        client.get_market_today_hours("XNAS")
    answer = client.get_market_today_hours("XNAS")

    assert type(answer) is MarketHours
    assert sent(http) == [FIRST_PAGE, FIRST_PAGE, get(hours_url("XNAS"))]


def test_the_dated_hours_are_asked_again(client: Client, http: HttpMock):
    http.get(hours_url("XNAS"), json=hours())

    first = client.get_market_hours("XNAS", "2026-01-02")
    again = client.get_market_hours("XNAS", "2026-01-02")

    assert first is not again
    assert sent(http) == [get(hours_url("XNAS"))] * 2
