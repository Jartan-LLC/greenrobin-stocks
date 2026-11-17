"""The one-symbol company reads: ratings, option events, earnings, news and splits.

Ratings, events and splits are read by instrument id, so each looks the symbol up first,
and that lookup raises for an unknown symbol. Robinhood answers earnings and news for a
symbol it doesn't know with nothing, as for a stock with nothing to report, so an empty
answer is followed by one lookup to tell the two apart. Nothing is remembered, and request
failures reach the caller unchanged.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._company.models import (
    Earnings,
    NewsArticle,
    OptionEvent,
    RatingOverview,
    Split,
)
from greenrobin_stocks._market_data._company.urls import (
    EARNINGS,
    EVENTS,
    news_url,
    ratings_url,
    splits_url,
)
from greenrobin_stocks._market_data._lookups import (
    IncompleteResponseError,
    instrument_id_for_symbol,
    normalize_symbol,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue, paginate, request


def ratings(state: ClientState, symbol: str) -> Routine[RatingOverview]:
    """``get_ratings``: the instrument id, then its ratings."""
    sent = normalize_symbol(symbol)
    instrument_id = yield from instrument_id_for_symbol(state, sent)
    answer = yield from request(state, "GET", ratings_url(instrument_id))
    return build(RatingOverview, answer)


def events(state: ClientState, symbol: str) -> Routine[list[OptionEvent]]:
    """``get_events``: the instrument id, then every page of its option events."""
    sent = normalize_symbol(symbol)
    instrument_id = yield from instrument_id_for_symbol(state, sent)
    items = yield from paginate(state, EVENTS, params={"equity_instrument_id": instrument_id})
    return [build(OptionEvent, item) for item in items]


def splits(state: ClientState, symbol: str) -> Routine[list[Split]]:
    """``get_splits``: the instrument id, then every page of its splits."""
    sent = normalize_symbol(symbol)
    instrument_id = yield from instrument_id_for_symbol(state, sent)
    items = yield from paginate(state, splits_url(instrument_id))
    return [build(Split, item) for item in items]


def _earnings_results(answer: JSONValue | None, symbol: str) -> list[JSONValue]:
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise IncompleteResponseError("results", subject=symbol)
    # A further page would be dropped unread, so an answer that links one is refused.
    if isinstance(answer, dict) and answer.get("next") not in (None, ""):
        raise IncompleteResponseError("next", subject=symbol)
    return results


def earnings(state: ClientState, symbol: str) -> Routine[list[Earnings]]:
    """``get_earnings``: one request; an empty answer is checked with one lookup."""
    sent = normalize_symbol(symbol)
    answer = yield from request(state, "GET", EARNINGS, params={"symbol": sent})
    records = [build(Earnings, item) for item in _earnings_results(answer, sent)]
    if not records:
        yield from instrument_id_for_symbol(state, sent)
    return records


def news(state: ClientState, symbol: str) -> Routine[list[NewsArticle]]:
    """``get_news``: every page; an empty answer is checked with one lookup."""
    sent = normalize_symbol(symbol)
    items = yield from paginate(state, news_url(sent))
    records = [build(NewsArticle, item) for item in items]
    if not records:
        yield from instrument_id_for_symbol(state, sent)
    return records
