"""The portfolio history of the default account, or of the account asked for.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the whole
list of requests sent.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    LoginRequiredError,
    PortfolioHistoricalSeries,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.accounts.history.support import (
    ACCOUNT_URLS,
    DEFAULT,
    LISTING_REQUEST,
    NUMBERS,
    OTHER,
    SPANS,
    chart,
    history_request,
    listing,
    listing_marking,
    listing_renumbering,
    listing_with_null_default_number,
    query_for,
    received_points,
    register_history,
    register_listing,
    sent,
)
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check
from tests.support import ANSWER_CLAUSE, LETTERED

pytestmark = pytest.mark.unit

UNLISTED = "910000009"
PLANTED = (*NUMBERS, *ACCOUNT_URLS, LETTERED, UNLISTED)

SPAN_VALUES = "'day', 'week', 'month', '3month', 'ytd', 'year', 'all'"
CHART_URL = "https://bonfire.robinhood.com/portfolio/performance/{id}/"
UNLISTED_MESSAGE = "account_number isn't one of the accounts Robinhood lists for this login"

WITH_AND_WITHOUT_NUMBER = pytest.mark.parametrize(
    "number", [pytest.param({}, id="default"), pytest.param({"account_number": OTHER}, id="given")]
)


def chart_with(**keys: Any) -> dict[str, Any]:
    """The chart answer with ``keys`` set, or removed where the value is ``...``."""
    answer = chart(OTHER)
    for name, value in keys.items():
        if value is ...:
            del answer[name]
        else:
            answer[name] = value
    return answer


def returns_line(answer: dict[str, Any]) -> dict[str, Any]:
    """The answer's ``returns`` line, to edit in place."""
    (line,) = (line for line in answer["lines"] if line["identifier"] == "returns")
    return line


def read_other(client: Client, http: HttpMock, answer: Any) -> PortfolioHistoricalSeries:
    """Read ``OTHER``'s history, answered with ``answer``, after the listing."""
    register_listing(http, listing())
    register_history(http, OTHER, json=answer)
    return client.get_historical_portfolio(account_number=OTHER)


# The default account's chart, after the listing


def test_the_defaults_read_the_listing_then_the_week_chart(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, DEFAULT)

    result = client.get_historical_portfolio()

    assert isinstance(result, PortfolioHistoricalSeries)
    assert sent(http) == [
        LISTING_REQUEST,
        (
            "GET",
            "https://bonfire.robinhood.com/portfolio/performance/910000001/",
            {
                "display_span": "week",
                "chart_type": "historical_portfolio",
                "include_all_hours": "true",
                "chart_style": "PERFORMANCE",
                "display_currency": "USD",
            },
        ),
    ]


# No default, no chart request


@pytest.mark.parametrize(
    ("payload", "count_marked"),
    [
        pytest.param(listing_marking(), 0, id="none"),
        pytest.param(listing_marking(DEFAULT, OTHER), 2, id="two"),
    ],
)
def test_an_undeterminable_default_raises_and_sends_no_chart_request(
    client: Client, http: HttpMock, payload: dict[str, Any], count_marked: int
):
    register_listing(http, payload)

    with pytest.raises(DefaultAccountError) as raised:
        client.get_historical_portfolio()

    assert (raised.value.listed, raised.value.marked) == (3, count_marked)
    assert sent(http) == [LISTING_REQUEST]


def test_a_default_without_a_number_raises_and_sends_no_chart_request(
    client: Client, http: HttpMock
):
    register_listing(http, listing_with_null_default_number())

    with pytest.raises(UnreadableFieldError, match=r"^Account\.account_number: "):
        client.get_historical_portfolio()

    assert sent(http) == [LISTING_REQUEST]


# The account asked for, checked against the listing


def test_a_given_number_sends_the_listing_then_its_chart_request(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, OTHER)

    result = client.get_historical_portfolio(account_number=OTHER)

    assert isinstance(result, PortfolioHistoricalSeries)
    assert sent(http) == [LISTING_REQUEST, history_request(OTHER)]


def test_a_number_in_another_letter_case_reads_the_chart_of_the_listings_spelling(
    client: Client, http: HttpMock
):
    register_listing(http, listing_renumbering(OTHER, LETTERED))
    register_history(http, LETTERED)

    client.get_historical_portfolio(account_number=LETTERED.lower())

    assert sent(http) == [LISTING_REQUEST, history_request(LETTERED)]


def test_an_unlisted_number_raises_after_the_listing_alone_naming_neither_number(
    client: Client, http: HttpMock
):
    register_listing(http, listing())

    with pytest.raises(ValueError) as raised, leak_check(*PLANTED):  # noqa: PT011 -- the message is compared whole
        client.get_historical_portfolio(account_number=UNLISTED)

    assert str(raised.value) == UNLISTED_MESSAGE
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param("", ValueError, id="empty"),
        pytest.param("../orders", ValueError, id="path"),
        pytest.param("AB 12", ValueError, id="space"),
        pytest.param("AB12?x=1", ValueError, id="query"),
        pytest.param(12345, TypeError, id="int"),
    ],
)
def test_a_refused_number_raises_without_its_value_and_sends_nothing(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be ") as raised:
        client.get_historical_portfolio(account_number=value)

    if value != "":
        assert str(value) not in str(raised.value)
    assert http.calls == []


# Every span is sent as given; any other value raises before anything is sent


@pytest.mark.parametrize("span", SPANS)
def test_each_span_is_sent_as_given(client: Client, http: HttpMock, span: str):
    answer = chart(OTHER)
    answer["display_span"] = span
    register_listing(http, listing())
    register_history(http, OTHER, query=query_for(span), json=answer)

    client.get_historical_portfolio(span=span, account_number=OTHER)  # pyright: ignore[reportArgumentType]

    assert sent(http) == [LISTING_REQUEST, history_request(OTHER, query_for(span))]


REFUSED = [
    pytest.param("5year", id="5year"),
    pytest.param("1year", id="1year"),
    pytest.param("Week", id="Week"),
    pytest.param("", id="empty"),
]


@WITH_AND_WITHOUT_NUMBER
@pytest.mark.parametrize("span", REFUSED)
def test_a_span_outside_its_list_raises_naming_it_and_sends_nothing(
    client: Client, http: HttpMock, number: dict[str, Any], span: object
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        client.get_historical_portfolio(span=span, **number)  # pyright: ignore[reportArgumentType]

    assert str(raised.value) == f"span must be one of {SPAN_VALUES}, not {span!r}"
    assert http.calls == []


def test_the_span_is_checked_before_the_account_number(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^span must be one of "):
        client.get_historical_portfolio(span="y", account_number="../orders")  # pyright: ignore[reportArgumentType]

    assert http.calls == []


@pytest.mark.parametrize("name", ["interval", "bounds"])
def test_interval_and_bounds_are_not_taken(client: Client, http: HttpMock, name: str):
    with pytest.raises(TypeError):
        client.get_historical_portfolio(**{name: "day"})  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# An answer that isn't the chart's shape raises after the chart request


def lines_with(*lines: Any) -> dict[str, Any]:
    """The chart answer with ``lines`` set to ``lines``."""
    return chart_with(lines=list(lines))


def returns_with(**keys: Any) -> dict[str, Any]:
    """The chart answer with its ``returns`` line's ``keys`` set, or removed where ``...``."""
    answer = chart(OTHER)
    line = returns_line(answer)
    for name, value in keys.items():
        if value is ...:
            del line[name]
        else:
            line[name] = value
    return answer


def benchmark_line() -> dict[str, Any]:
    """A line with another identifier, holding a point of its own."""
    return {"identifier": "benchmark", "segments": [{"points": [received_points(chart())[0]]}]}


SHAPES = [
    pytest.param([], "the answer isn't an object", id="list"),
    pytest.param("chart", "the answer isn't an object", id="string"),
    pytest.param(5, "the answer isn't an object", id="number"),
    pytest.param(chart_with(lines=...), "the answer holds no lines list", id="no-lines"),
    pytest.param(chart_with(lines=None), "the answer holds no lines list", id="null-lines"),
    pytest.param(chart_with(lines={}), "the answer holds no lines list", id="object-lines"),
    pytest.param(lines_with(5), "a line of the answer isn't an object", id="line-number"),
    pytest.param(lines_with(None), "a line of the answer isn't an object", id="line-null"),
    pytest.param(lines_with(), "the answer holds no returns line", id="no-line"),
    pytest.param(
        lines_with(benchmark_line()), "the answer holds no returns line", id="other-line-only"
    ),
    pytest.param(
        lines_with(returns_line(chart()), returns_line(chart())),
        "the answer holds more than one returns line",
        id="two-returns-lines",
    ),
    pytest.param(
        returns_with(segments=...), "the returns line holds no segments list", id="no-segments"
    ),
    pytest.param(
        returns_with(segments={}), "the returns line holds no segments list", id="object-segments"
    ),
    pytest.param(
        returns_with(segments=[5]),
        "a segment of the returns line holds no points list",
        id="segment-number",
    ),
    pytest.param(
        returns_with(segments=[{}]),
        "a segment of the returns line holds no points list",
        id="no-points",
    ),
    pytest.param(
        returns_with(segments=[{"points": {}}]),
        "a segment of the returns line holds no points list",
        id="object-points",
    ),
]


@pytest.mark.parametrize(("answer", "detail"), SHAPES)
def test_an_answer_of_another_shape_raises_with_the_answer_after_the_chart_request(
    client: Client, http: HttpMock, answer: Any, detail: str
):
    with pytest.raises(UnexpectedResponseError) as raised:
        read_other(client, http, answer)

    assert raised.value.status is None
    assert raised.value.body == answer
    assert str(raised.value) == f"unexpected answer: GET {CHART_URL}: {detail}; {ANSWER_CLAUSE}"
    assert sent(http) == [LISTING_REQUEST, history_request(OTHER)]


@pytest.mark.parametrize(
    "segments",
    [
        pytest.param([], id="no-segments"),
        pytest.param([{"points": list[Any]()}, {"points": list[Any]()}], id="empty"),
    ],
)
def test_no_points_in_the_returns_line_read_an_empty_history(
    client: Client, http: HttpMock, segments: list[Any]
):
    series = read_other(client, http, returns_with(segments=segments))

    assert series.points == []


def test_a_line_with_another_identifier_before_the_returns_line_is_skipped(
    client: Client, http: HttpMock
):
    answer = lines_with(benchmark_line(), returns_line(chart()))

    series = read_other(client, http, answer)

    assert series.points is not None
    assert [point.raw for point in series.points] == received_points(chart())


# The span list must hold the span asked, when it lists any


@pytest.mark.parametrize("span", SPANS)
def test_a_span_list_without_the_asked_span_raises(client: Client, http: HttpMock, span: str):
    # GIVEN an answer echoing the span asked, whose span list holds every other span
    answer = chart(OTHER)
    answer["display_span"] = span
    answer["spans"]["available_spans"] = [
        entry for entry in answer["spans"]["available_spans"] if entry["query_value"] != span
    ]
    register_listing(http, listing())
    register_history(http, OTHER, query=query_for(span), json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_historical_portfolio(span=span, account_number=OTHER)  # pyright: ignore[reportArgumentType]

    assert raised.value.status is None
    assert raised.value.body == answer
    assert str(raised.value) == (
        f"unexpected answer: GET {CHART_URL}: the answer's span list doesn't hold the span asked "
        f"for; {ANSWER_CLAUSE}"
    )
    assert sent(http) == [LISTING_REQUEST, history_request(OTHER, query_for(span))]


def spans_with(**keys: Any) -> dict[str, Any]:
    """The chart answer with its span list's ``keys`` set, or removed where ``...``."""
    answer = chart(OTHER)
    for name, value in keys.items():
        if value is ...:
            del answer["spans"][name]
        else:
            answer["spans"][name] = value
    return answer


def query_values(value: object) -> dict[str, Any]:
    """The chart answer with every listed span's ``query_value`` set, or removed where ``...``."""
    answer = chart(OTHER)
    for entry in answer["spans"]["available_spans"]:
        if value is ...:
            del entry["query_value"]
        else:
            entry["query_value"] = value
    return answer


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(chart_with(spans=...), id="no-spans"),
        pytest.param(chart_with(spans=None), id="null-spans"),
        pytest.param(chart_with(spans=""), id="empty-text-spans"),
        pytest.param(chart_with(spans={}), id="empty-spans"),
        pytest.param(spans_with(available_spans=...), id="no-list"),
        pytest.param(spans_with(available_spans=None), id="null-list"),
        pytest.param(spans_with(available_spans=""), id="empty-text-list"),
        pytest.param(spans_with(available_spans=[]), id="empty-list"),
        pytest.param(query_values(...), id="no-query-values"),
        pytest.param(query_values(None), id="null-query-values"),
        pytest.param(query_values(""), id="empty-query-values"),
    ],
)
def test_a_span_list_the_models_read_as_empty_isnt_checked(
    client: Client, http: HttpMock, answer: dict[str, Any]
):
    series = read_other(client, http, answer)

    assert series.points is not None
    assert len(series.points) == len(received_points(chart()))


@pytest.mark.parametrize("spans", [[], "week", 5, True], ids=["list", "text", "number", "bool"])
def test_a_span_list_that_isnt_an_object_raises_naming_the_field(
    client: Client, http: HttpMock, spans: object
):
    with pytest.raises(UnreadableFieldError) as raised:
        read_other(client, http, chart_with(spans=spans))

    assert str(raised.value) == (
        f"PortfolioHistoricalSeries.spans: expected a JSON object; {ANSWER_CLAUSE}"
    )


# A failing chart request raises the request path's exception, once


FAILURES = [
    pytest.param({"status": 404, "json": {"detail": "Not found."}}, RequestRefusedError, id="404"),
    pytest.param({"status": 500}, RequestRefusedError, id="500"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    pytest.param({"body": "<html>"}, UnexpectedResponseError, id="not-json"),
]


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failing_chart_request_raises_after_the_listing_and_one_request(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    register_listing(http, listing())
    register_history(http, OTHER, **reply)

    with pytest.raises(error) as raised:
        client.get_historical_portfolio(account_number=OTHER)

    assert type(raised.value) is error
    if "status" in reply:
        assert isinstance(raised.value, RequestRefusedError)
        assert raised.value.status == reply["status"]
    if "json" in reply:
        assert isinstance(raised.value, RequestRefusedError)
        assert raised.value.body == {"detail": "Not found."}
    assert sent(http) == [LISTING_REQUEST, history_request(OTHER)]


def test_a_404_after_the_listing_raises_with_nothing_sent_after_it(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, DEFAULT, status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_historical_portfolio()

    assert raised.value.status == 404
    assert sent(http) == [LISTING_REQUEST, history_request(DEFAULT)]


# A listing page that isn't a page of results raises before any chart request


@WITH_AND_WITHOUT_NUMBER
def test_a_listing_page_without_results_raises_and_sends_no_chart_request(
    client: Client, http: HttpMock, number: dict[str, Any]
):
    register_listing(http, {"next": None})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_historical_portfolio(**number)

    assert raised.value.body == {"next": None}
    assert sent(http) == [LISTING_REQUEST]


# No planted account number or URL in a record or a message


def test_the_defaults_case_leaks_no_account_number(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, DEFAULT)

    with leak_check(*PLANTED):
        client.get_historical_portfolio()


def test_the_given_number_case_leaks_no_account_number(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, OTHER)

    with leak_check(*PLANTED):
        client.get_historical_portfolio(account_number=OTHER)


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_the_failure_cases_leak_no_account_number(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    register_listing(http, listing())
    register_history(http, DEFAULT, **reply)

    with pytest.raises(error), leak_check(*PLANTED):
        client.get_historical_portfolio()

    http.reset()
    register_listing(http, listing())
    register_history(http, OTHER, **reply)

    with pytest.raises(error), leak_check(*PLANTED):
        client.get_historical_portfolio(account_number=OTHER)


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(chart_with(lines=...), id="no-lines"),
        pytest.param(lines_with(), id="no-returns-line"),
        pytest.param(spans_with(available_spans=[{"query_value": "day"}]), id="span-unlisted"),
    ],
)
def test_the_answer_shape_failures_leak_no_account_number(
    client: Client, http: HttpMock, answer: dict[str, Any]
):
    register_listing(http, listing())
    register_history(http, OTHER, json=answer)

    with pytest.raises(UnexpectedResponseError), leak_check(*PLANTED):
        client.get_historical_portfolio(account_number=OTHER)


# Nothing remembered: each call reads the listing again


def test_each_call_reads_the_listing_again_and_follows_a_moved_marker(
    client: Client, http: HttpMock
):
    register_listing(http, listing_marking(DEFAULT))
    register_listing(http, listing_marking(OTHER))
    register_history(http, DEFAULT)
    register_history(http, OTHER)

    client.get_historical_portfolio()
    client.get_historical_portfolio()

    assert sent(http) == [
        LISTING_REQUEST,
        history_request(DEFAULT),
        LISTING_REQUEST,
        history_request(OTHER),
    ]


# The login guard


@WITH_AND_WITHOUT_NUMBER
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, number: dict[str, Any]
):
    with pytest.raises(LoginRequiredError):
        logged_out_client.get_historical_portfolio(**number)

    assert http.calls == []
