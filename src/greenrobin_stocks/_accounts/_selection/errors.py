"""The exceptions raised when the account listing gives a call no single account to use.

``DefaultAccountError``: a call finds no single default account to use.
``MultipleProductAccountsError``: Robinhood lists several accounts of a product whose methods
act on the login's one account of it.
"""

from typing import Literal, TypeAlias

from greenrobin_stocks._core import GreenrobinStocksError

# The products whose methods act on the login's one account of the product.
AccountProduct: TypeAlias = Literal["crypto", "futures", "event contracts"]

# How a message names one account of each product.
ACCOUNT_NOUNS: dict[AccountProduct, str] = {
    "crypto": "crypto account",
    "futures": "futures account",
    "event contracts": "event-contract account",
}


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

    A bank deposit or withdrawal is the exception: it can only use the default account, so it
    raises this given ``account_number`` too, and adds a note that no transfer can be made until
    the listing has a single default account. Passing ``account_number`` doesn't help. Given
    ``account_number``, the number is checked against the listing first: one the listing doesn't
    hold, one matching two listed numbers only when letter case is ignored, or one naming an IRA
    or an account whose type Robinhood didn't send raises ``ValueError`` instead, as every number
    does when no account is listed.

    Example:
        >>> from greenrobin_stocks import DefaultAccountError
        >>> try:
        ...     rh.load_account_profile()
        ... except DefaultAccountError as error:
        ...     print((error.listed, error.marked))
        ...     for part in str(error).split("; "):
        ...         print(part)
        (3, 0)
        no single default account: Robinhood listed 3 account(s) and marked 0 as the default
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
            message = "no default account: Robinhood lists no account for this login"
        else:
            message = (
                f"no single default account: Robinhood listed {listed} account(s) and marked "
                f"{marked} as the default; pass account_number to choose one"
            )
        super().__init__(message)


class MultipleProductAccountsError(GreenrobinStocksError):
    """Robinhood lists several accounts of a product whose methods act on the login's one.

    Raised by a crypto, futures or event-contract method, other than a Crypto Trading API
    method, after the product's account listing is read, when it holds more than one account
    of the product; nothing else is sent. No argument chooses among them: use a login with
    one account of the product. The message gives the product and how many accounts were
    listed, never which.

    Example:
        >>> from greenrobin_stocks import MultipleProductAccountsError
        >>> try:
        ...     rh.load_futures_profile()
        ... except MultipleProductAccountsError as error:
        ...     print((error.product, error.listed))
        ...     for part in str(error).split(", and "):
        ...         print(part)
        ('futures', 2)
        no single futures account: Robinhood lists 2 futures accounts for this login
        no argument chooses one

    Attributes:
        product: ``"crypto"``, ``"futures"`` or ``"event contracts"``.
        listed: How many accounts of the product the listing held.
    """

    def __init__(self, *, product: AccountProduct, listed: int) -> None:
        """Build the exception from the product and the listing's count of its accounts.

        Args:
            product: ``"crypto"``, ``"futures"`` or ``"event contracts"``.
            listed: How many accounts of the product the listing held.
        """
        self.product = product
        self.listed = listed
        noun = ACCOUNT_NOUNS[product]
        super().__init__(
            f"no single {noun}: Robinhood lists {listed} {noun}s for this login, and no "
            "argument chooses one"
        )
