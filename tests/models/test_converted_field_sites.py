"""Each area field read by its own conversion names the value it expects, not the conversion.

One case per ``converted_field`` declaration in the package: a value the field's conversion
refuses, built through the field's own model.
"""

import pytest

from greenrobin_stocks import (
    CryptoCurrencyPair,
    FuturesContract,
    NewsArticle,
    OptionChain,
    PortfolioHistoricalPoint,
    StockPosition,
    StockQuoteUpdate,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._options._lookups.indexes import IndexRecord
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

# The model, the payload key, a value its conversion refuses, and the message's field path
# and description.
SITES = [
    pytest.param(
        PortfolioHistoricalPoint,
        "timestamp",
        "soon",
        "PortfolioHistoricalPoint.timestamp",
        "a number of seconds since the epoch",
        id="history-timestamp",
    ),
    pytest.param(
        StockPosition,
        "avg_cost_affected_reason",
        1,
        "StockPosition.avg_cost_affected_reason",
        "a list of strings",
        id="position-reasons",
    ),
    pytest.param(
        CryptoCurrencyPair,
        "features",
        "a",
        "CryptoCurrencyPair.features",
        "a list of whole numbers",
        id="pair-features",
    ),
    pytest.param(
        CryptoCurrencyPair,
        "order_book_zoom_multipliers",
        ["x"],
        "CryptoCurrencyPair.order_book_zoom_multipliers",
        "a list of decimal numbers",
        id="pair-zoom",
    ),
    pytest.param(
        CryptoCurrencyPair,
        "supported_monetization_models",
        [1],
        "CryptoCurrencyPair.supported_monetization_models",
        "a list of strings",
        id="pair-models",
    ),
    pytest.param(
        FuturesContract,
        "settlementStartTime",
        "8.30",
        "FuturesContract.settlement_start_time",
        "a time of day (HH:MM or HH:MM:SS)",
        id="futures-settlement-start",
    ),
    pytest.param(
        NewsArticle,
        "related_instruments",
        ["not-an-id"],
        "NewsArticle.related_instruments",
        "a list of hyphenated UUIDs",
        id="news-instruments",
    ),
    pytest.param(
        IndexRecord,
        "tradable_chain_ids",
        ["not-an-id"],
        "IndexRecord.tradable_chain_ids",
        "a list of hyphenated UUIDs",
        id="index-chains",
    ),
    pytest.param(
        OptionChain,
        "expiration_dates",
        ["2026-13-01"],
        "OptionChain.expiration_dates",
        "a list of dates (YYYY-MM-DD)",
        id="chain-expirations",
    ),
    pytest.param(
        StockQuoteUpdate,
        "bid_time",
        "soon",
        "StockQuoteUpdate.bid_time",
        "a whole number of milliseconds since the epoch",
        id="quote-bid-time",
    ),
    pytest.param(
        StockQuoteUpdate,
        "ask_time",
        "soon",
        "StockQuoteUpdate.ask_time",
        "a whole number of milliseconds since the epoch",
        id="quote-ask-time",
    ),
]


@pytest.mark.parametrize(("model", "key", "value", "field", "description"), SITES)
def test_a_refused_value_names_the_value_the_field_expects(
    model: type[Model], key: str, value: object, field: str, description: str
):
    with pytest.raises(UnreadableFieldError) as raised:
        build(model, {key: value})

    assert str(raised.value) == f"{field}: expected {description}; {ANSWER_CLAUSE}"
