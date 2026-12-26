"""The argument rules of the market reads: each refusal raises before anything is sent.

Every case runs on ``Client`` and ``AsyncClient`` through the harness. Each asserts the
exception class and message, that no request was sent, and that nothing was logged in
place of the error.
"""

import datetime
import logging
from collections.abc import Callable

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

DATE = "2026-01-02"
# The reads taking ``market``, with the arguments after it.
MARKET_READS = [
    pytest.param("get_market_today_hours", (), id="today"),
    pytest.param("get_market_next_open_hours", (), id="next-open"),
    pytest.param("get_market_hours", (DATE,), id="on-date"),
    pytest.param("get_market_next_open_hours_after_date", (DATE,), id="after-date"),
]
DATED_READS = [
    pytest.param("get_market_hours", id="on-date"),
    pytest.param("get_market_next_open_hours_after_date", id="after-date"),
]
BAD_MARKETS = [
    pytest.param(5, TypeError, "market must be a str, not int", id="int"),
    pytest.param("", ValueError, "market must not be empty or blank", id="empty"),
    pytest.param("   ", ValueError, "market must not be empty or blank", id="blank"),
    pytest.param(
        "XN/AS",
        ValueError,
        "market must hold only ASCII letters and digits, not 'XN/AS'",
        id="slash",
    ),
    pytest.param(
        " XN AS ",
        ValueError,
        "market must hold only ASCII letters and digits, not ' XN AS '",
        id="space",
    ),
]
FORM = "date must be a calendar day written YYYY-MM-DD, not "
BAD_DATES = [
    pytest.param(
        20260102,
        TypeError,
        "date must be a datetime.date or a str written YYYY-MM-DD, not int",
        id="int",
    ),
    pytest.param(
        datetime.datetime(2026, 1, 2, 9, 30, tzinfo=datetime.UTC),
        TypeError,
        "date must be a datetime.date or a str written YYYY-MM-DD, not datetime; the day a "
        "datetime falls on depends on its time zone, so pass its .date() or a string",
        id="datetime",
    ),
    pytest.param("2026-02-30", ValueError, f"{FORM}'2026-02-30'", id="no-such-day"),
    pytest.param("01-02-2026", ValueError, f"{FORM}'01-02-2026'", id="month-day-year"),
    pytest.param("20260102", ValueError, f"{FORM}'20260102'", id="basic-form"),
    pytest.param("", ValueError, f"{FORM}''", id="empty"),
    pytest.param(" 2026-01-02", ValueError, f"{FORM}' 2026-01-02'", id="leading-space"),
]
BAD_DIRECTIONS = [
    pytest.param(1, TypeError, "direction must be a str, not int", id="int"),
    pytest.param("", ValueError, "direction must be 'up' or 'down', not ''", id="empty"),
    pytest.param(
        "sideways", ValueError, "direction must be 'up' or 'down', not 'sideways'", id="other"
    ),
]


def assert_refused_quietly(
    call: Callable[[], object],
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    error: type[Exception],
    message: str,
) -> None:
    caplog.set_level(logging.DEBUG)

    with pytest.raises(error) as raised:
        call()

    assert type(raised.value) is error
    assert str(raised.value) == message
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert len(http.calls) == 0
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert [r for r in caplog.records if r.name.startswith("greenrobin_stocks._market_data")] == []


# A bad market, on each hours read


@pytest.mark.parametrize(("method", "after"), MARKET_READS)
@pytest.mark.parametrize(("market", "error", "message"), BAD_MARKETS)
def test_a_bad_market_is_refused_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    method: str,
    after: tuple[str, ...],
    market: object,
    error: type[Exception],
    message: str,
):
    assert_refused_quietly(
        lambda: getattr(client, method)(market, *after), http, caplog, error, message
    )


# A bad date, on both dated reads


@pytest.mark.parametrize("method", DATED_READS)
@pytest.mark.parametrize(("date", "error", "message"), BAD_DATES)
def test_a_bad_date_is_refused_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    method: str,
    date: object,
    error: type[Exception],
    message: str,
):
    assert_refused_quietly(
        lambda: getattr(client, method)("XNAS", date), http, caplog, error, message
    )


@pytest.mark.parametrize("method", DATED_READS)
def test_the_market_is_checked_before_the_date(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, method: str
):
    assert_refused_quietly(
        lambda: getattr(client, method)("XN/AS", "01-02-2026"),
        http,
        caplog,
        ValueError,
        "market must hold only ASCII letters and digits, not 'XN/AS'",
    )


@pytest.mark.parametrize(("direction", "error", "message"), BAD_DIRECTIONS)
def test_a_bad_direction_is_refused_before_any_request(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    direction: object,
    error: type[Exception],
    message: str,
):
    assert_refused_quietly(
        lambda: client.get_top_movers_sp500(direction),  # pyright: ignore[reportArgumentType] -- refused input
        http,
        caplog,
        error,
        message,
    )
