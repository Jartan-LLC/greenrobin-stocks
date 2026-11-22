"""The futures slot's exception and batch report, and the product names they carry.

``UnknownContractError`` and ``UnknownContract`` are product-neutral, so one ``except``
covers both products and the ``product`` attribute tells them apart. A read of one
contract, or of its quote, turns a 404 into ``UnknownContractError`` through
``unknown_on_not_found``.
"""

from dataclasses import KW_ONLY, dataclass
from typing import Literal, TypeAlias, TypeVar

from greenrobin_stocks._core import GreenrobinStocksError, Routine
from greenrobin_stocks._request import RequestRefusedError

__all__: list[str] = ["UnknownContract", "UnknownContractError"]

# The products the slot serves, as each exception and report names them.
Product: TypeAlias = Literal["futures", "event contracts"]

_T = TypeVar("_T")

_NOT_FOUND = 404

# How a message names each product's contract, and its account.
CONTRACT_NOUNS: dict[Product, str] = {
    "futures": "futures contract",
    "event contracts": "event contract",
}
ACCOUNT_NOUNS: dict[Product, str] = {
    "futures": "futures account",
    "event contracts": "event-contract account",
}


def _exactly_one(symbol: str | None, contract_id: str | None) -> None:
    if (symbol is None) == (contract_id is None):
        msg = "give exactly one of symbol and contract_id"
        raise TypeError(msg)


class UnknownContractError(GreenrobinStocksError):
    """No contract has the symbol or the id a contract lookup or a quote read asked for.

    Raised when Robinhood answers the lookup or the quote with 404, or with no contract or
    quote for what was asked. A 404 is chained as the ``__cause__``, a
    ``RequestRefusedError`` holding Robinhood's status and body.

    Example:
        >>> from greenrobin_stocks import UnknownContractError
        >>> error = UnknownContractError(product="futures", symbol="ESZ26")
        >>> (error.product, error.symbol, error.contract_id)
        ('futures', 'ESZ26', None)
        >>> str(error)
        "no futures contract has the symbol 'ESZ26'"

    Attributes:
        product: ``"futures"`` or ``"event contracts"``.
        symbol: For a read by symbol, the symbol as sent, trimmed and upper-cased, also when
            the contract found has no quote; ``None`` for a read by id.
        contract_id: For a read by id, the id as sent, trimmed and lower-cased; ``None`` for a
            read by symbol.
    """

    def __init__(
        self, *, product: Product, symbol: str | None = None, contract_id: str | None = None
    ) -> None:
        """Build the exception for one symbol or one id, naming it and the product.

        Args:
            product: ``"futures"`` or ``"event contracts"``.
            symbol: The symbol no contract has.
            contract_id: The id no contract has.

        Raises:
            TypeError: Neither or both of ``symbol`` and ``contract_id`` are given.
        """
        _exactly_one(symbol, contract_id)
        self.product = product
        self.symbol = symbol
        self.contract_id = contract_id
        asked = f"the symbol {symbol!r}" if symbol is not None else f"the id {contract_id!r}"
        super().__init__(f"no {CONTRACT_NOUNS[product]} has {asked}")


def unknown_on_not_found(routine: Routine[_T], error: UnknownContractError) -> Routine[_T]:
    """Run ``routine``; a 404 it raises becomes ``error``, chained from the refusal.

    Raises:
        UnknownContractError: ``routine`` raised a ``RequestRefusedError`` with status 404.
    """
    try:
        return (yield from routine)
    except RequestRefusedError as refusal:
        if refusal.status != _NOT_FOUND:
            raise
        raise error from refusal


@dataclass(frozen=True)
class UnknownContract:
    """A contract a batched quote read found no quote for, in the place its quote would be.

    A batched read returns one entry per distinct contract asked, in the order asked; a
    contract Robinhood left out of its answer, or answered with ``null``, gets this report
    instead of a quote. Keep the quotes with ``isinstance(entry, FuturesQuote)`` and the like.

    Example:
        >>> from greenrobin_stocks import UnknownContract
        >>> UnknownContract("futures", contract_id="0f8fad5b-d9cb-469f-a165-70867728950e")
        UnknownContract(product='futures', symbol=None, contract_id='0f8fad5b-d9cb-469f-a165-70867728950e')

    Attributes:
        product: ``"futures"`` or ``"event contracts"``.
        symbol: The symbol of a contract named by symbol; ``None`` in the reports of the
            batched quote reads, which name contracts by id.
        contract_id: The id as sent, trimmed and lower-cased; ``None`` for a contract named by
            symbol.
    """

    product: Product
    _: KW_ONLY
    symbol: str | None = None
    contract_id: str | None = None

    def __post_init__(self) -> None:
        """Refuse a report naming neither or both of a symbol and an id.

        Raises:
            TypeError: Neither or both of ``symbol`` and ``contract_id`` are given.
        """
        _exactly_one(self.symbol, self.contract_id)
