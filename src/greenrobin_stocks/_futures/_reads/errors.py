"""The futures slot's shared read vocabulary: its exception, the batch report and the checks.

``UnknownContractError`` and ``UnknownContract`` are product-neutral, so one ``except``
covers both products and the ``product`` attribute tells them apart. The checks, the batch
matching and the choice of a product's entry in the one Ceres accounts list serve both
products' routines; nothing here sends a request.
"""

from collections.abc import Iterable, Sequence
from dataclasses import KW_ONLY, dataclass
from typing import TypeAlias, TypeVar, cast

from greenrobin_stocks._core import GreenrobinStocksError
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError

__all__: list[str] = ["UnknownContract", "UnknownContractError"]

# The one list of a login's Ceres accounts, futures and event contracts alike (the
# finding's ``#### account`` entries).
ACCOUNTS_URL = "https://api.robinhood.com/ceres/v1/accounts/"

# One contract id, or several, as a batched quote read's ``contract_ids`` takes them.
ContractIds: TypeAlias = str | Iterable[str]

# A symbol or id never holds these; each would change the URL or the comma-separated list.
_REFUSED = ("/", "?", "#", ",")

_Q = TypeVar("_Q")

# An item without a ``data`` key, told apart from one whose ``data`` is ``null``.
_MISSING = object()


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
        symbol: The symbol as sent, trimmed and upper-cased; ``None`` for a lookup by id.
        contract_id: The id as sent, trimmed and lower-cased; ``None`` for a lookup by symbol.
    """

    def __init__(
        self, *, product: str, symbol: str | None = None, contract_id: str | None = None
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
        noun = "futures contract" if product == "futures" else "event contract"
        super().__init__(f"no {noun} has {asked}")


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
        symbol: The symbol as sent; ``None`` when the contract was named by id.
        contract_id: The id as sent, trimmed and lower-cased; ``None`` when named by symbol.
    """

    product: str
    _: KW_ONLY
    symbol: str | None = None
    contract_id: str | None = None

    def __post_init__(self) -> None:
        """Refuse a report naming neither or both of a symbol and an id.

        Raises:
            TypeError: Neither or both of ``symbol`` and ``contract_id`` are given.
        """
        _exactly_one(self.symbol, self.contract_id)


def _checked(value: object, argument: str) -> str:
    if not isinstance(value, str):
        msg = f"{argument} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    trimmed = value.strip()
    if not trimmed:
        msg = f"{argument} is empty after trimming"
        raise ValueError(msg)
    if any(character in trimmed for character in _REFUSED):
        msg = f"{argument} must not hold any of {' '.join(_REFUSED)}"
        raise ValueError(msg)
    return trimmed


def checked_symbol(symbol: object) -> str:
    """Return a contract symbol trimmed and upper-cased, as it is sent.

    Raises:
        TypeError: ``symbol`` isn't a ``str``.
        ValueError: ``symbol`` is empty after trimming, or holds ``/``, ``?``, ``#`` or ``,``.
    """
    return _checked(symbol, "symbol").upper()


def checked_contract_id(contract_id: object, argument: str = "contract_id") -> str:
    """Return a contract id trimmed and lower-cased, as it is sent.

    Raises:
        TypeError: ``contract_id`` isn't a ``str``.
        ValueError: ``contract_id`` is empty after trimming, or holds ``/``, ``?``, ``#`` or
            ``,``.
    """
    return _checked(contract_id, argument).lower()


def checked_contract_ids(contract_ids: object, argument: str = "contract_ids") -> list[str]:
    """Return the distinct ids asked, each as ``checked_contract_id`` sends it, in first-asked order.

    A ``str`` is one id; any other iterable is read once, in order.

    Raises:
        TypeError: ``contract_ids`` is neither a ``str`` nor iterable, or an item isn't a
            ``str``; the message names the item's position.
        ValueError: An item is empty after trimming, or holds ``/``, ``?``, ``#`` or ``,``.
    """
    if isinstance(contract_ids, str):
        return [checked_contract_id(contract_ids, argument)]
    if not isinstance(contract_ids, Iterable):
        msg = f"{argument} must be a str or an iterable of str, not {type(contract_ids).__name__}"
        raise TypeError(msg)
    ids: dict[str, None] = {}
    for index, item in enumerate(cast("Iterable[object]", contract_ids)):
        ids[checked_contract_id(item, f"{argument}[{index}]")] = None
    return list(ids)


def matched_by_id(
    asked: Sequence[str],
    quotes: Iterable[tuple[str | None, _Q]],
    *,
    product: str,
    url: str,
    body: object,
) -> list[_Q | UnknownContract]:
    """Return one entry per id asked, in that order: its quote, or its ``UnknownContract``.

    Each quote is matched by its own id, compared lower-cased, never by its position.

    Args:
        asked: The ids sent, lower-cased.
        quotes: Each quote of the answer with the id it names, ``None`` when it names none.
        product: The product, for the reports.
        url: The URL the quotes were read from, for the error.
        body: The answer, for the error.

    Raises:
        UnexpectedResponseError: A quote names no id or an id not asked, or two quotes name
            one id.
    """
    wanted = set(asked)
    found: dict[str, _Q] = {}
    for quote_id, quote in quotes:
        key = None if quote_id is None else quote_id.lower()
        if key is None or key not in wanted or key in found:
            raise UnexpectedResponseError(
                method="GET", url=url, body=body, detail="quotes don't match the ids sent"
            )
        found[key] = quote
    return [found.get(i, UnknownContract(product, contract_id=i)) for i in asked]


def quote_payloads(answer: JSONValue, *, url: str, bare: bool = False) -> list[JSONValue]:
    """Return the quotes of a quotes answer's ``data`` list, each its item's ``data``.

    A ``null`` item, or an item whose ``data`` is ``null``, is Robinhood's report of a
    contract and is left out, so the contract gets its ``UnknownContract``.

    Args:
        answer: The decoded answer.
        url: The URL it was read from, for the error.
        bare: Whether an item without a ``data`` key is the quote itself.

    Raises:
        UnexpectedResponseError: The answer has no ``data`` list, or an item holds no quote.
    """
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(data, list):
        raise UnexpectedResponseError(method="GET", url=url, body=answer, detail="no data list")
    quotes: list[JSONValue] = []
    for item in data:
        if item is None:
            continue
        inner: object = _MISSING
        if isinstance(item, dict):
            inner = item if bare and "data" not in item else item.get("data", _MISSING)
        if inner is None:
            continue
        if not isinstance(inner, dict):
            raise UnexpectedResponseError(
                method="GET", url=url, body=answer, detail="a data item holds no quote"
            )
        quotes.append(cast("JSONValue", inner))
    return quotes


def product_account(
    entries: Iterable[JSONValue], *, account_type: str, account_number: str | None
) -> JSONValue:
    """Return the first accounts-list entry of ``account_type``, tied to ``account_number``.

    With ``account_number`` ``None``, the first entry of the type, in Robinhood's order, is
    the login's. A number, already checked by ``check_account_number``, ties to an entry
    whose ``rhsAccountNumber`` (the brokerage account's) or ``rhfAccountNumber`` equals it,
    the two link fields the finding shows.

    Args:
        entries: Every page's entries of the accounts list.
        account_type: The ``accountType`` marking the product's account, compared exactly.
        account_number: The caller's checked account number, or ``None``.

    Returns:
        The entry, or ``None`` when no entry of the type has the tie.

    Raises:
        UnexpectedResponseError: An entry read before the one found isn't an object.
    """
    for entry in entries:
        if not isinstance(entry, dict):
            raise UnexpectedResponseError(
                method="GET", url=ACCOUNTS_URL, body=entry, detail="an account is not an object"
            )
        if entry.get("accountType") != account_type:
            continue
        links = (entry.get("rhsAccountNumber"), entry.get("rhfAccountNumber"))
        if account_number is None or account_number in links:
            return entry
    return None


def account_path_id(account_id: str | None, *, product: str) -> str:
    """Return a resolved account's id, as an account-scoped URL's path takes it.

    Raises:
        UnexpectedResponseError: The account has no id, or one holding ``/``, ``?``, ``#``
            or ``,``; nothing further is sent.
    """
    if account_id is None or any(character in account_id for character in _REFUSED):
        detail = f"the {product} account has no id" if account_id is None else "account id refused"
        raise UnexpectedResponseError(method="GET", url=ACCOUNTS_URL, detail=detail)
    return account_id
