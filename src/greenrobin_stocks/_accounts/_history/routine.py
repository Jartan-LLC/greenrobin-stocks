"""The portfolio-history routine, its URL and the chart's fixed query.

The routine checks its arguments' form before its first request, reads the account listing
and matches the account against it, then reads the chart. It checks the answer's lines, the
account it names and its span list, and catches nothing, logs nothing and remembers nothing.
"""

from collections.abc import Mapping
from typing import Final

from greenrobin_stocks._accounts._history.arguments import check_history_arguments
from greenrobin_stocks._accounts._history.models import (
    PortfolioHistoricalSeries,
    series_from_answer,
)
from greenrobin_stocks._accounts._selection import (
    account_of_read,
    check_account_number,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, request

PERFORMANCE_URL = "https://bonfire.robinhood.com/portfolio/performance/"
# The web app's query beside the span. The style and the currency are pinned, since an
# account's saved chart settings could otherwise set them.
CHART_QUERY: Final[Mapping[str, str]] = {
    "chart_type": "historical_portfolio",
    "include_all_hours": "true",
    "chart_style": "PERFORMANCE",
    "display_currency": "USD",
}


def portfolio_history(
    state: ClientState, *, span: object, account_number: str | None
) -> Routine[PortfolioHistoricalSeries]:
    """Read the portfolio performance chart of the account asked for, or of the default account.

    Args:
        state: The client's state.
        span: How far back the history goes; checked before anything is sent.
        account_number: The account's number, or ``None`` for the default account.

    Returns:
        The history.

    Raises:
        ValueError: ``span`` is outside its list, or ``account_number`` is refused.
        TypeError: ``account_number`` isn't a ``str``.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default.
        UnexpectedResponseError: A page of the account listing isn't a page of results,
            or links off Robinhood's hosts; or the chart's answer isn't the chart's shape,
            names another account than the one read or none, or its span list doesn't hold
            ``span``.
        UnreadableFieldError: A value can't be read.
    """
    checked = check_history_arguments(span)
    accounts = yield from read_accounts_asked(
        state, None if account_number is None else check_account_number(account_number)
    )
    url = f"{PERFORMANCE_URL}{accounts.asked[0]}/"
    params = {"display_span": checked, **CHART_QUERY}
    answer = yield from request(state, "GET", url, params=params)
    if not isinstance(answer, dict):
        raise _unexpected(url, answer, "the answer isn't an object")
    series = series_from_answer(answer, _returns_points(url, answer))
    account_of_read(
        series.account_number,
        accounts.listed,
        accounts.asked,
        record="the portfolio history",
        url=url,
        body=answer,
    )
    listed = _listed_spans(series)
    # In the reads so far, Robinhood answered a span it doesn't list with one day's chart and
    # no error. With no span listed, the check is skipped on purpose: the history doesn't need
    # the list, and raising would fail every call if Robinhood dropped it.
    if listed and checked not in listed:
        raise _unexpected(url, answer, "the answer's span list doesn't hold the span asked for")
    return series


def _listed_spans(series: PortfolioHistoricalSeries) -> list[str]:
    """The spans the answer's span list names; none when the list is absent or names none."""
    entries = series.spans.available_spans if series.spans else None
    return [entry.query_value for entry in entries or () if entry.query_value is not None]


def _returns_points(url: str, answer: dict[str, JSONValue]) -> list[JSONValue]:
    """The points of the answer's one ``returns`` line, across its segments, in order.

    Another line is skipped: the chart can hold more than one.

    Raises:
        UnexpectedResponseError: The answer has no list of object lines, no single
            ``returns`` line, or a segment without a ``points`` list.
    """
    lines = answer.get("lines")
    if not isinstance(lines, list):
        raise _unexpected(url, answer, "the answer holds no lines list")
    if not all(isinstance(line, dict) for line in lines):
        raise _unexpected(url, answer, "a line of the answer isn't an object")
    found = [
        line for line in lines if isinstance(line, dict) and line.get("identifier") == "returns"
    ]
    if not found:
        raise _unexpected(url, answer, "the answer holds no returns line")
    if len(found) > 1:
        raise _unexpected(url, answer, "the answer holds more than one returns line")
    segments = found[0].get("segments")
    if not isinstance(segments, list):
        raise _unexpected(url, answer, "the returns line holds no segments list")
    points: list[JSONValue] = []
    for segment in segments:
        listed = segment.get("points") if isinstance(segment, dict) else None
        if not isinstance(listed, list):
            raise _unexpected(url, answer, "a segment of the returns line holds no points list")
        points.extend(listed)
    return points


def _unexpected(url: str, answer: JSONValue, detail: str) -> UnexpectedResponseError:
    """The error for an unexpected chart answer, with the answer as ``body``."""
    return UnexpectedResponseError(method="GET", url=url, body=answer, detail=detail)
