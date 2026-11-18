"""The exception a futures or event-contract cancel raises before it is sent, for account state.

It is neither a ``ValueError``, which a refused argument raises, nor a request failure: it
derives from ``GreenrobinStocksError`` alone, so a caller can handle it apart, and one
``except GreenrobinStocksError`` catches it with every other library exception. It is
product-neutral, as the reads' ``UnknownContractError`` is: ``product`` tells the two
products apart.
"""

from greenrobin_stocks._core import GreenrobinStocksError

__all__: list[str] = ["NoContractAccountError"]

# How the message names each product's account and what is traded.
_ACCOUNT_NOUNS = {"futures": "futures account", "event contracts": "event-contract account"}


class NoContractAccountError(GreenrobinStocksError):
    """The login has no account for the product, so it can't act on the product's orders.

    Raised by every futures and event-contract order and cancel method after the product's
    account read, when that read finds no account for the product; nothing else is sent: no
    cancel or order request, and no request naming an empty account id. Open the account in
    Robinhood before trading the product.

    Example:
        >>> from greenrobin_stocks import NoContractAccountError
        >>> error = NoContractAccountError(product="futures")
        >>> error.product
        'futures'
        >>> str(error)
        'this login has no futures account: open one in Robinhood before trading futures'

    Attributes:
        product: ``"futures"`` or ``"event contracts"``.
    """

    def __init__(self, *, product: str) -> None:
        """Build the exception for one product, naming it in the message.

        Args:
            product: ``"futures"`` or ``"event contracts"``.
        """
        self.product = product
        account = _ACCOUNT_NOUNS.get(product, f"{product} account")
        super().__init__(
            f"this login has no {account}: open one in Robinhood before trading {product}"
        )
