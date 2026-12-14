"""The one-symbol company reads: ratings, earnings, news and splits.

Ratings and splits are read by instrument id, so each looks the symbol up first,
and that lookup raises for an unknown symbol. Robinhood answers earnings and news for a
symbol it doesn't know with nothing, as for a stock with nothing to report, so an empty
answer is followed by one lookup to tell the two apart. Request failures reach the caller
unchanged.
"""

from collections.abc import Mapping
from typing import TypeVar

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._company.models import (
    Earnings,
    NewsArticle,
    RatingOverview,
    Split,
)
from greenrobin_stocks._market_data._company.urls import (
    EARNINGS,
    news_url,
    ratings_url,
    splits_url,
)
from greenrobin_stocks._market_data._lookups import (
    instrument_for_symbol,
    instrument_id_for_symbol,
)
from greenrobin_stocks._market_data._shared import normalize_symbol
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import paginate, request

_M = TypeVar("_M", bound=Model)


def ratings(state: ClientState, symbol: str) -> Routine[RatingOverview]:
    """``get_ratings``: the instrument id, then its ratings."""
    instrument_id = yield from instrument_id_for_symbol(state, symbol)
    answer = yield from request(state, "GET", ratings_url(instrument_id))
    return build(RatingOverview, answer)


def splits(state: ClientState, symbol: str) -> Routine[list[Split]]:
    """``get_splits``: the instrument id, then every page of its splits."""
    instrument_id = yield from instrument_id_for_symbol(state, symbol)
    items = yield from paginate(state, splits_url(instrument_id))
    return [build(Split, item) for item in items]


def earnings(state: ClientState, symbol: str) -> Routine[list[Earnings]]:
    """``get_earnings``: every page; an empty answer is checked with one lookup."""
    sent = normalize_symbol(symbol)
    return (yield from _records_or_lookup(state, sent, Earnings, EARNINGS, {"symbol": sent}))


def news(state: ClientState, symbol: str) -> Routine[list[NewsArticle]]:
    """``get_news``: every page; an empty answer is checked with one lookup."""
    sent = normalize_symbol(symbol)
    return (yield from _records_or_lookup(state, sent, NewsArticle, news_url(sent)))


def _records_or_lookup(
    state: ClientState,
    sent: str,
    model: type[_M],
    url: str,
    params: Mapping[str, str] | None = None,
) -> Routine[list[_M]]:
    """Read every page of ``url`` as ``model``s; an empty answer looks ``sent`` up once."""
    items = yield from paginate(state, url, params=params)
    records = [build(model, item) for item in items]
    if not records:
        yield from instrument_for_symbol(state, sent)
    return records
