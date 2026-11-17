"""The markets' own exception."""

from greenrobin_stocks._core import GreenrobinStocksError


class UnknownMarketError(GreenrobinStocksError):
    """No market in Robinhood's markets list has the MIC a call asked for.

    Raised by the reads that look the market up in the list, before any hours request.

    Example:
        >>> from greenrobin_stocks import UnknownMarketError
        >>> error = UnknownMarketError("XNYZ")
        >>> error.market
        'XNYZ'
        >>> print(error)
        Robinhood lists no market with the MIC 'XNYZ': get_markets lists the valid ones

    Attributes:
        market: The MIC as it was looked up: trimmed and upper-cased.
    """

    def __init__(self, market: str) -> None:
        """Build the exception for ``market``.

        Args:
            market: The MIC no listed market has.
        """
        self.market = market
        super().__init__(
            f"Robinhood lists no market with the MIC {market!r}: get_markets lists the valid ones"
        )
