"""The exception raised when a call given no account number finds no default account."""

from greenrobin_stocks._core import GreenrobinStocksError


class DefaultAccountError(GreenrobinStocksError):
    """Robinhood's account listing gives no default account.

    The listing holds no account, or holds several and marks none or several of them as the
    default; the only listed account is the default, marked or not. Raised by a call given
    no ``account_number`` after the account listing is read and before any request that
    would read or act on an account, so the call reads or acts on no account. With several
    accounts listed, pass ``account_number`` to choose one; when the login lists no account,
    there is none to choose. With several accounts listed, the message gives how many were
    listed and how many were marked, never which; with none, it says the login lists no
    account.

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
        if listed == 0:
            message = "No default account: Robinhood lists no account for this login"
        else:
            message = (
                f"No single default account: Robinhood listed {listed} account(s) and marked "
                f"{marked} as the default; pass account_number to choose one"
            )
        super().__init__(message)
