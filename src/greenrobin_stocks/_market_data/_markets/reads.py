"""The routines behind the market methods.

Each routine checks its arguments before its first request and remembers nothing. Requests
go through the request path, whose exceptions reach the caller unchanged: nothing here
catches one.
"""

from typing import NamedTuple

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._inputs.time_input import check_day, day_text
from greenrobin_stocks._market_data._markets.arguments import (
    checked_direction,
    checked_market,
    normalized_mic,
)
from greenrobin_stocks._market_data._markets.errors import UnknownMarketError
from greenrobin_stocks._market_data._markets.models import Market, MarketHours, Mover
from greenrobin_stocks._market_data._markets.urls import MARKETS, MOVERS, market_hours_url
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import (
    IncompleteResponseError,
    JSONValue,
    UnexpectedResponseError,
    is_robinhood_url,
    paginate,
    parsed_url,
    request,
)


class _Read(NamedTuple):
    """Hours read from Robinhood, with the URL they were requested at."""

    hours: MarketHours
    url: str


def markets(state: ClientState) -> Routine[list[Market]]:
    """``get_markets``: every page of ``markets/``."""
    items = yield from paginate(state, MARKETS)
    return [build(Market, item) for item in items]


def market_hours(state: ClientState, market: object, date: object) -> Routine[MarketHours]:
    """``get_market_hours``: one request to ``markets/<MARKET>/hours/<date>/``."""
    checked = checked_market(market)
    return (yield from _hours_on(state, checked, date)).hours


def today_hours(state: ClientState, market: object) -> Routine[MarketHours]:
    """``get_market_today_hours``: the markets list, then the matching market's link."""
    checked = checked_market(market)
    return (yield from _today_hours(state, checked)).hours


def next_open_hours(state: ClientState, market: object) -> Routine[MarketHours]:
    """``get_market_next_open_hours``: today's hours, then their ``next_open_hours`` link."""
    checked = checked_market(market)
    today = yield from _today_hours(state, checked)
    return (yield from _follow_next_open(state, today, checked)).hours


def next_open_hours_after_date(
    state: ClientState, market: object, date: object
) -> Routine[MarketHours]:
    """``get_market_next_open_hours_after_date``: the hours on ``date``, then their link."""
    checked = checked_market(market)
    on_date = yield from _hours_on(state, checked, date)
    return (yield from _follow_next_open(state, on_date, checked)).hours


def top_movers_sp500(state: ClientState, direction: object) -> Routine[list[Mover]]:
    """``get_top_movers_sp500``: every page of ``midlands/movers/sp500/?direction=``."""
    checked = checked_direction(direction)
    items = yield from paginate(state, MOVERS, params={"direction": checked})
    return [build(Mover, item) for item in items]


def _hours_on(state: ClientState, market: str, date: object) -> Routine[_Read]:
    """Check ``date``, then read a checked market's hours on it, with one request."""
    url = market_hours_url(market, day_text(check_day(date, "date")))
    answer = yield from request(state, "GET", url)
    return _Read(build(MarketHours, answer), url)


def _today_hours(state: ClientState, market: str) -> Routine[_Read]:
    """Look ``market`` up in the whole list and follow its ``todays_hours`` link.

    Every listed item's ``mic`` is read with :func:`_listed_mic`, then only the first match is
    built into a ``Market``, so another market's malformed field doesn't fail the lookup.
    """
    items = yield from paginate(state, MARKETS)
    matches = [item for item in items if _listed_mic(item) == market]
    if not matches:
        raise UnknownMarketError(market)
    found = build(Market, matches[0])
    return (
        yield from _follow(
            state, found.todays_hours, field="todays_hours", market=market, held_by=(found, MARKETS)
        )
    )


def _follow_next_open(state: ClientState, read: _Read, market: str) -> Routine[_Read]:
    """Follow the ``next_open_hours`` link of hours ``read`` for ``market``."""
    return (
        yield from _follow(
            state,
            read.hours.next_open_hours,
            field="next_open_hours",
            market=market,
            held_by=(read.hours, read.url),
        )
    )


def _listed_mic(item: JSONValue) -> str | None:
    """Read a listed item's ``mic`` as ``Market`` reads it, trimmed and upper-cased.

    Only ``mic`` is built, so an item that isn't an object, or a ``mic`` that isn't a string,
    raises the ``UnreadableFieldError`` a full build would: a market skipped for a malformed
    ``mic`` would make a listed market read as unknown.
    """
    payload = {"mic": item.get("mic")} if isinstance(item, dict) else item
    mic = build(Market, payload).mic
    return None if mic is None else normalized_mic(mic)


def _follow(
    state: ClientState,
    link: str | None,
    *,
    field: str,
    market: str,
    held_by: tuple[Model, str],
) -> Routine[_Read]:
    """Request the hours at ``link``, only once it is checked to be on Robinhood's hosts.

    The session's ``Authorization`` header goes with the request, so a link off
    Robinhood's HTTPS hosts is refused before anything is sent to it.

    Args:
        state: The client's state.
        link: The link from Robinhood's answer, ``None`` when it has none.
        field: The link's field name, for the error.
        market: The checked market, for the error.
        held_by: The record holding the link and the URL of the answer it came in, for the
            error.

    Returns:
        The hours at the link, requested with the link as given, and the link.

    Raises:
        IncompleteResponseError: The link is absent.
        UnexpectedResponseError: The link doesn't parse, or isn't ``https`` on
            ``robinhood.com`` or a subdomain; ``url`` is the answer's and ``body`` the record.
    """
    if link is None:
        raise IncompleteResponseError(field, subject=market)
    url = parsed_url(link)
    if url is None or not is_robinhood_url(url):
        record, answer_url = held_by
        raise UnexpectedResponseError(
            method="GET",
            url=answer_url,
            body=record.raw,
            detail=f"its {field} link isn't an https URL on robinhood.com or a subdomain",
        )
    answer = yield from request(state, "GET", link)
    return _Read(build(MarketHours, answer), link)
