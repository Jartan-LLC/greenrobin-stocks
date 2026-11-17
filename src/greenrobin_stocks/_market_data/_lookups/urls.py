"""The endpoints the lookups send to."""

INSTRUMENTS = "https://api.robinhood.com/instruments/"
QUOTES = "https://api.robinhood.com/quotes/"


def market_quote_url(instrument_id: str) -> str:
    """The URL of one instrument's quote, by its id."""
    return f"https://api.robinhood.com/marketdata/quotes/{instrument_id}/"


def pricebook_url(instrument_id: str) -> str:
    """The URL of one instrument's pricebook snapshot, by its id."""
    return f"https://api.robinhood.com/marketdata/pricebook/snapshots/{instrument_id}/"
