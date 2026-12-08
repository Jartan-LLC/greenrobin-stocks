"""The endpoints the market reads send to."""

MARKETS = "https://api.robinhood.com/markets/"
MOVERS = "https://api.robinhood.com/midlands/movers/sp500/"


def market_hours_url(market: str, date: str) -> str:
    """Return the URL of ``market``'s hours on ``date``.

    Args:
        market: A checked MIC.
        date: The day, written ``YYYY-MM-DD`` by ``day_text``.

    Returns:
        The hours URL.
    """
    return f"{MARKETS}{market}/hours/{date}/"
