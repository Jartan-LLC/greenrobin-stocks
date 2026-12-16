"""The futures slot's exception and batch report, and the product names they carry.

``UnknownContractError`` and ``UnknownContract`` are product-neutral, so one ``except``
covers both products and the ``product`` attribute tells them apart.
"""

from dataclasses import KW_ONLY, dataclass
from typing import Literal, TypeAlias

from greenrobin_stocks._core import GreenrobinStocksError

__all__: list[str] = ["UnknownContract", "UnknownContractError"]

# The products the slot serves, as each exception and report names them.
Product: TypeAlias = Literal["futures", "event contracts"]


# How a message names each product's contract.
CONTRACT_NOUNS: dict[Product, str] = {
    "futures": "futures contract",
    "event contracts": "event contract",
}


class UnknownContractError(GreenrobinStocksError):
    """A contract read found no contract, or no quote, for the symbol or id it asked for.

    Three cases, told apart by the attributes:

    - No contract has the symbol or the id asked: the lookup answers 404, or with no contract.
      ``symbol`` or ``contract_id`` holds what was asked, the other is ``None``.
    - The contract a quote read by symbol found has no quote: ``symbol`` holds the symbol
      asked and ``contract_id`` the id of the contract found, so ``contract_id`` set beside
      ``symbol`` means the contract exists.
    - A quote read by id finds no quote for the id: ``contract_id`` holds the id asked. The
      message says only that no quote was found, since Robinhood's answer doesn't tell an
      unknown id from a contract with no quote.

    A 404 is chained as the ``__cause__``, a ``RequestRefusedError`` holding Robinhood's
    status and body; an answer with no contract or quote has no cause. So for a quote read by
    id, a ``__cause__`` means Robinhood answered 404, and none means it answered with no
    quote.

    Example:
        >>> from greenrobin_stocks import UnknownContractError
        >>> try:
        ...     rh.get_futures_contract("ESZ26")
        ... except UnknownContractError as error:
        ...     print((error.product, error.symbol, error.contract_id))
        ...     print(error)
        ('futures', 'ESZ26', None)
        no futures contract has the symbol 'ESZ26'

    Attributes:
        product: ``"futures"`` or ``"event contracts"``.
        symbol: For a read by symbol, the symbol as sent, trimmed and upper-cased; ``None``
            for a read by id.
        contract_id: For a read by id, the id as sent, trimmed and lower-cased. For a quote
            read by symbol whose contract has no quote, the id of the contract found.
            ``None`` when no contract has the symbol.
    """

    def __init__(
        self,
        *,
        product: Product,
        symbol: str | None = None,
        contract_id: str | None = None,
        quote_missing: bool = False,
    ) -> None:
        """Build the exception for one case, naming the product and what was asked.

        Args:
            product: ``"futures"`` or ``"event contracts"``.
            symbol: The symbol asked.
            contract_id: The id asked, or for a quote read by symbol, the found contract's.
            quote_missing: Whether a quote, rather than a contract, is missing.

        Raises:
            TypeError: The arguments match no case: without ``quote_missing``, neither or
                both of ``symbol`` and ``contract_id``; with it, no ``contract_id``.
        """
        if quote_missing and contract_id is None:
            msg = "give contract_id for a missing quote"
            raise TypeError(msg)
        if not quote_missing and (symbol is None) == (contract_id is None):
            msg = "give exactly one of symbol and contract_id for a missing contract"
            raise TypeError(msg)
        self.product = product
        self.symbol = symbol
        self.contract_id = contract_id
        noun = CONTRACT_NOUNS[product]
        if not quote_missing:
            asked = f"the symbol {symbol!r}" if symbol is not None else f"the id {contract_id!r}"
            message = f"no {noun} has {asked}"
        elif symbol is not None:
            message = f"the {noun} with the symbol {symbol!r} has no quote"
        else:
            message = f"no {noun} quote was found for the id {contract_id!r}"
        super().__init__(message)


@dataclass(frozen=True)
class UnknownContract:
    """A contract a batched quote read found no quote for, in the place its quote would be.

    A batched read returns one entry per distinct contract asked, in the order asked; a
    contract Robinhood left out of its answer, or answered with ``null``, gets this report
    instead of a quote. Robinhood's answer doesn't tell a contract with no quote from an id no
    contract has, so the report may mark either. Keep the quotes with
    ``isinstance(entry, FuturesQuote)`` and the like.

    Example:
        >>> from greenrobin_stocks import UnknownContract
        >>> UnknownContract("futures", contract_id="0f8fad5b-d9cb-469f-a165-70867728950e")
        UnknownContract(product='futures', contract_id='0f8fad5b-d9cb-469f-a165-70867728950e')

    Attributes:
        product: ``"futures"`` or ``"event contracts"``.
        contract_id: The id as sent, trimmed and lower-cased.
    """

    product: Product
    _: KW_ONLY
    contract_id: str
