"""The exception raised when no single account is marked as the default."""

from greenrobin_stocks._core import GreenrobinStocksError


class DefaultAccountError(GreenrobinStocksError):
    """Robinhood's account listing marks no account, or several, as the default.

    Raised by a call given no ``account_number`` before anything else is sent, so the call
    acts on no account. Pass ``account_number`` to choose one. The message gives how many
    accounts were listed and how many were marked, never which.

    Example:
        >>> from greenrobin_stocks import DefaultAccountError
        >>> error = DefaultAccountError(listed=3, marked=0)
        >>> (error.listed, error.marked)
        (3, 0)
        >>> for part in str(error).split("; "):
        ...     print(part)
        No single default account: Robinhood listed 3 account(s) and marked 0 as the default
        pass account_number to choose one

    Attributes:
        listed: How many accounts the listing held.
        marked: How many of them were marked as the default.
    """

    def __init__(self, *, listed: int, marked: int) -> None:
        """Build the exception from the listing's counts.

        Args:
            listed: How many accounts the listing held.
            marked: How many of them were marked as the default.
        """
        self.listed = listed
        self.marked = marked
        super().__init__(
            f"No single default account: Robinhood listed {listed} account(s) and marked "
            f"{marked} as the default; pass account_number to choose one"
        )
