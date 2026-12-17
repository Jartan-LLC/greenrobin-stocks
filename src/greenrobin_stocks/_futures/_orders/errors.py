"""The exception a futures cancel raises before it is sent, for account state.

It is neither a ``ValueError``, which a refused argument raises, nor a request failure: it
derives from ``GreenrobinStocksError`` alone, so a caller can handle it apart, and one
``except GreenrobinStocksError`` catches it with every other library exception.
"""

from greenrobin_stocks._accounts import ACCOUNT_NOUNS
from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._futures._reads.errors import Product

__all__: list[str] = ["NoContractAccountError"]


class NoContractAccountError(GreenrobinStocksError):
    """The login has no account for the product, so it can't act on the product's orders.

    Raised by ``cancel_futures_order`` after the futures account read, when that read finds
    no futures account; nothing else is sent. Open the account in Robinhood before trading
    the product.

    Example:
        >>> from greenrobin_stocks import NoContractAccountError
        >>> try:
        ...     rh.cancel_futures_order("f0f0f0f0-0000-4000-8000-0000000000d1")
        ... except NoContractAccountError as error:
        ...     print(error.product)
        ...     print(error)
        futures
        this login has no futures account: open one in Robinhood before trading futures

    Attributes:
        product: The product whose account is missing. Its type names both products;
            ``cancel_futures_order`` raises it with ``"futures"``.
    """

    def __init__(self, *, product: Product) -> None:
        """Build the exception for one product, naming it in the message.

        Args:
            product: ``"futures"`` or ``"event contracts"``.
        """
        self.product = product
        super().__init__(
            f"this login has no {ACCOUNT_NOUNS[product]}: open one in Robinhood before "
            f"trading {product}"
        )
