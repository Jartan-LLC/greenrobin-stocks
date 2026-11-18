"""The futures read routines, their URLs, and the tick and step functions (LI-002).

Each read is a routine over a client's ``ClientState``, so the futures methods and the
futures order routines compose them with ``yield from``. Every request carries
``Rh-Contract-Protected: true``, which every public source sets for the futures endpoints.
The argument checks run at the top of each routine, before its first request. No routine
logs, retries or remembers an answer.

Each URL and answer shape rests on its ``#### <surface>`` entry under ``## Futures`` of
``specs/release-4.0.0/futures-and-event-contracts.md``.
"""

from decimal import Decimal

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._reads.errors import (
    ContractIds,
    UnknownContract,
    UnknownContractError,
    checked_contract_id,
    checked_contract_ids,
    checked_symbol,
    matched_by_id,
    quote_payloads,
)
from greenrobin_stocks._futures._reads.futures_models import FuturesContract, FuturesQuote
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import (
    JSONValue,
    RequestRefusedError,
    UnexpectedResponseError,
    paginate,
    request,
)

PRODUCT = "futures"
HEADERS = {"Rh-Contract-Protected": "true"}
CONTRACTS_URL = "https://api.robinhood.com/arsenal/v1/futures/contracts"
QUOTES_URL = "https://api.robinhood.com/marketdata/futures/quotes/v1/"

_NOT_FOUND = 404


def contract_by_symbol_url(symbol: str) -> str:
    """Return the URL of the contract lookup by ``symbol``."""
    return f"https://api.robinhood.com/arsenal/v1/futures/contracts/symbol/{symbol}/"


def contract_by_id_url(contract_id: str) -> str:
    """Return the URL of the contract lookup by ``contract_id``."""
    return f"{CONTRACTS_URL}/{contract_id}"


def _lookup(state: ClientState, url: str, error: UnknownContractError) -> Routine[JSONValue]:
    """Send one lookup GET; a 404 raises ``error``, chained from the refusal."""
    try:
        return (yield from request(state, "GET", url, headers=HEADERS))
    except RequestRefusedError as refusal:
        if refusal.status != _NOT_FOUND:
            raise
        raise error from refusal


def _contract(
    payload: JSONValue, *, url: str, answer: JSONValue, error: UnknownContractError
) -> FuturesContract:
    """Build the contract ``payload`` holds; ``error`` when it holds none."""
    if payload is None or (isinstance(payload, dict) and payload.get("id") is None):
        raise error
    if not isinstance(payload, dict):
        raise UnexpectedResponseError(method="GET", url=url, body=answer, detail="no contract")
    return build(FuturesContract, payload)


def read_futures_contract(state: ClientState, symbol: object) -> Routine[FuturesContract]:
    """Read the contract named ``symbol``, trimmed and upper-cased, from its ``result``.

    Raises:
        UnknownContractError: Robinhood answers 404, or with no contract.
        UnexpectedResponseError: The answer isn't an object, or its ``result`` isn't one.
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty or holds ``/``, ``?``, ``#`` or ``,``; nothing is sent.
    """
    sent = checked_symbol(symbol)
    url = contract_by_symbol_url(sent)
    error = UnknownContractError(product=PRODUCT, symbol=sent)
    answer = yield from _lookup(state, url, error)
    if not isinstance(answer, dict):
        raise UnexpectedResponseError(method="GET", url=url, body=answer, detail="not an object")
    return _contract(answer.get("result"), url=url, answer=answer, error=error)


def read_futures_contract_by_id(
    state: ClientState, contract_id: object
) -> Routine[FuturesContract]:
    """Read the contract with ``contract_id``, trimmed and lower-cased; it has no envelope.

    Raises:
        UnknownContractError: Robinhood answers 404, or with no contract.
        UnexpectedResponseError: The answer isn't an object.
        TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
        ValueError: ``contract_id`` is empty or holds ``/``, ``?``, ``#`` or ``,``; nothing
            is sent.
    """
    sent = checked_contract_id(contract_id)
    url = contract_by_id_url(sent)
    error = UnknownContractError(product=PRODUCT, contract_id=sent)
    answer = yield from _lookup(state, url, error)
    return _contract(answer, url=url, answer=answer, error=error)


def read_futures_contracts(
    state: ClientState, *, contract_ids: object = None, product_ids: object = None
) -> Routine[list[FuturesContract]]:
    """Read the contracts with any of ``contract_ids`` or of any of ``product_ids``.

    Each given criterion goes as Robinhood's comma-separated ``contractIds`` or
    ``productIds``; every page is read. A criterion given with no id leaves nothing to
    match, so with no other criterion the answer is ``[]`` and nothing is sent.

    Raises:
        TypeError: Both criteria are ``None``, or one isn't a ``str`` or an iterable of
            ``str``; nothing is sent.
        ValueError: An id is empty or holds ``/``, ``?``, ``#`` or ``,``; nothing is sent.
    """
    if contract_ids is None and product_ids is None:
        msg = "give contract_ids, product_ids or both"
        raise TypeError(msg)
    params: dict[str, str] = {}
    for key, argument, value in (
        ("contractIds", "contract_ids", contract_ids),
        ("productIds", "product_ids", product_ids),
    ):
        ids = None if value is None else checked_contract_ids(value, argument)
        if ids:
            params[key] = ",".join(ids)
    if not params:
        return []
    items = yield from paginate(state, CONTRACTS_URL, params=params, headers=HEADERS)
    return [build(FuturesContract, item) for item in items]


def _read_quotes(
    state: ClientState, ids: list[str]
) -> Routine[list[FuturesQuote | UnknownContract]]:
    """Read the quotes of ``ids`` in one request, matched to them by id."""
    params = {"ids": ",".join(ids)}
    answer = yield from request(state, "GET", QUOTES_URL, params=params, headers=HEADERS)
    quotes = [build(FuturesQuote, p) for p in quote_payloads(answer, url=QUOTES_URL)]
    return matched_by_id(
        ids,
        ((quote.instrument_id, quote) for quote in quotes),
        product=PRODUCT,
        url=QUOTES_URL,
        body=answer,
    )


def read_futures_quote_by_id(state: ClientState, contract_id: object) -> Routine[FuturesQuote]:
    """Read the quote of the contract with ``contract_id``, trimmed and lower-cased.

    Raises:
        UnknownContractError: Robinhood answers 404, or with no quote for the id.
        UnexpectedResponseError: The answer has no ``data`` list, holds a quote for another
            id, or two quotes.
        TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
        ValueError: ``contract_id`` is empty or holds ``/``, ``?``, ``#`` or ``,``; nothing
            is sent.
    """
    sent = checked_contract_id(contract_id)
    try:
        (entry,) = yield from _read_quotes(state, [sent])
    except RequestRefusedError as refusal:
        if refusal.status != _NOT_FOUND:
            raise
        raise UnknownContractError(product=PRODUCT, contract_id=sent) from refusal
    if isinstance(entry, UnknownContract):
        raise UnknownContractError(product=PRODUCT, contract_id=sent)
    return entry


def read_futures_quote(state: ClientState, contract: FuturesContract) -> Routine[FuturesQuote]:
    """Read the quote of ``contract``, by its id, in one request.

    Raises:
        UnknownContractError: As ``read_futures_quote_by_id`` raises it.
        UnexpectedResponseError: As ``read_futures_quote_by_id`` raises it.
        ValueError: ``contract`` has no id; nothing is sent.
    """
    if contract.id is None:
        msg = "the contract has no id"
        raise ValueError(msg)
    return (yield from read_futures_quote_by_id(state, contract.id))


def read_futures_quote_by_symbol(state: ClientState, symbol: object) -> Routine[FuturesQuote]:
    """Look the contract ``symbol`` names up, then read its quote by its id."""
    contract = yield from read_futures_contract(state, symbol)
    return (yield from read_futures_quote(state, contract))


def read_futures_quotes_by_id(
    state: ClientState, contract_ids: ContractIds
) -> Routine[list[FuturesQuote | UnknownContract]]:
    """Read the quotes of every distinct id of ``contract_ids``, in one request.

    The finding shows no limit on the ids of one request and no pages, so one request
    carries them all. ``[]`` asked sends nothing.

    Raises:
        UnexpectedResponseError: The answer has no ``data`` list, holds a quote for an id
            not asked, or two for one id.
        TypeError: ``contract_ids`` isn't a ``str`` or an iterable of ``str``; nothing is sent.
        ValueError: An id is empty or holds ``/``, ``?``, ``#`` or ``,``; nothing is sent.
    """
    ids = checked_contract_ids(contract_ids)
    if not ids:
        return []
    return (yield from _read_quotes(state, ids))


def futures_price_ticks(contract: FuturesContract, price: Decimal) -> tuple[Decimal, ...]:  # noqa: ARG001 -- LI-002's frozen signature
    """Return the price ticks that apply to ``price`` on ``contract``: here, none.

    Robinhood's futures contract carries no tick field (the finding's ``Price tick:``; the
    tick is on the product's ``priceIncrements``, whose format isn't shown), so there is
    no tick to give and the result is ``()``.

    Args:
        contract: The contract.
        price: The price an order would send.

    Returns:
        ``()``.
    """
    return ()


def futures_quantity_step(contract: FuturesContract) -> Decimal | None:  # noqa: ARG001 -- LI-002's frozen signature
    """Return the quantity step of ``contract``: here, ``None``.

    Robinhood's futures contract carries no step field (the finding's ``Quantity step:``).

    Args:
        contract: The contract.

    Returns:
        ``None``.
    """
    return None
