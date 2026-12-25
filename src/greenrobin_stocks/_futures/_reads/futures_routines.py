"""The futures read routines and their URLs, over the login's account.

Each read is a routine over a client's ``ClientState``, so the futures methods and the
futures order routines compose them with ``yield from``. Every futures request goes through
``futures_requests``' entry points, which attach the futures header. The
argument checks run at the top of each routine, before its first request. No routine logs,
remembers an answer or adds a retry of its own.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._reads.accounts import account_url
from greenrobin_stocks._futures._reads.checks import (
    ContractIds,
    checked_contract_id,
    checked_contract_ids,
    checked_symbol,
)
from greenrobin_stocks._futures._reads.errors import UnknownContract, UnknownContractError
from greenrobin_stocks._futures._reads.futures_models import (
    FuturesAccount,
    FuturesContract,
    FuturesOrder,
    FuturesPnl,
    FuturesPosition,
    FuturesQuote,
)
from greenrobin_stocks._futures._reads.futures_requests import (
    PRODUCT,
    futures_get,
    futures_pages,
    resolve_futures_account,
)
from greenrobin_stocks._futures._reads.quotes import (
    matched_by_id,
    quote_payloads,
    read_quote_by_id,
    unknown_on_not_found,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import IncompleteResponseError, JSONValue, UnexpectedResponseError

CONTRACTS_URL = "https://api.robinhood.com/arsenal/v1/futures/contracts"
QUOTES_URL = "https://api.robinhood.com/marketdata/futures/quotes/v1/"


def contract_by_symbol_url(symbol: str) -> str:
    """Return the URL of the contract lookup by ``symbol``."""
    return f"{CONTRACTS_URL}/symbol/{symbol}/"


def contract_by_id_url(contract_id: str) -> str:
    """Return the URL of the contract lookup by ``contract_id``."""
    return f"{CONTRACTS_URL}/{contract_id}"


def _lookup(state: ClientState, url: str, error: UnknownContractError) -> Routine[JSONValue]:
    """Send one lookup GET; a 404 raises ``error``, chained from the refusal."""
    return (yield from unknown_on_not_found(futures_get(state, url), error))


def _contract(
    payload: JSONValue, *, url: str, answer: JSONValue, error: UnknownContractError
) -> FuturesContract:
    """Build the contract ``payload`` holds.

    ``None`` or an empty object holds no contract and raises ``error``. A contract with no id
    is a record missing a field, so it raises ``IncompleteResponseError`` naming what was
    asked, not ``error``, which would say no contract exists.
    """
    if payload is None or payload == {}:
        raise error
    if not isinstance(payload, dict):
        raise UnexpectedResponseError(
            method="GET", url=url, body=answer, detail="the answer holds no contract"
        )
    contract = build(FuturesContract, payload)
    if contract.id is None:
        raise IncompleteResponseError("id", subject=error.symbol or error.contract_id)
    return contract


def read_futures_contract(state: ClientState, symbol: object) -> Routine[FuturesContract]:
    """Read the contract named ``symbol``, trimmed and upper-cased, from its ``result``.

    Raises:
        UnknownContractError: Robinhood answers 404, or with no contract.
        IncompleteResponseError: The contract found has no id.
        UnexpectedResponseError: The answer isn't an object, or its ``result`` isn't one.
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: As ``checked_identifier`` raises it; nothing is sent.
    """
    sent = checked_symbol(symbol)
    url = contract_by_symbol_url(sent)
    error = UnknownContractError(product=PRODUCT, symbol=sent)
    answer = yield from _lookup(state, url, error)
    if not isinstance(answer, dict):
        raise UnexpectedResponseError(
            method="GET", url=url, body=answer, detail="the answer isn't an object"
        )
    return _contract(answer.get("result"), url=url, answer=answer, error=error)


def read_futures_contract_by_id(
    state: ClientState, contract_id: object
) -> Routine[FuturesContract]:
    """Read the contract with ``contract_id``, trimmed and lower-cased; it has no envelope.

    Raises:
        UnknownContractError: Robinhood answers 404, or with no contract.
        IncompleteResponseError: The contract found has no id.
        UnexpectedResponseError: The answer isn't an object.
        TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
        ValueError: As ``checked_identifier`` raises it; nothing is sent.
    """
    sent = checked_contract_id(contract_id)
    url = contract_by_id_url(sent)
    error = UnknownContractError(product=PRODUCT, contract_id=sent)
    answer = yield from _lookup(state, url, error)
    return _contract(answer, url=url, answer=answer, error=error)


def read_futures_contracts(
    state: ClientState, *, contract_ids: object = None, product_ids: object = None
) -> Routine[list[FuturesContract]]:
    """Read the contracts by ``contract_ids`` or by ``product_ids``, one request per page.

    The criterion that isn't ``None`` goes as Robinhood's comma-separated ``contractIds`` or
    ``productIds``. Every page is read. A criterion holding no id gives ``[]``, and nothing
    is sent.

    Raises:
        UnexpectedResponseError: As ``paginate`` raises it.
        TypeError: Neither or both criteria are given, or the one given isn't a ``str`` or
            an iterable of ``str``; nothing is sent.
        ValueError: As ``checked_identifier`` raises it; nothing is sent.
    """
    if (contract_ids is None) == (product_ids is None):
        msg = "give exactly one of contract_ids and product_ids"
        raise TypeError(msg)
    if contract_ids is not None:
        key, ids = "contractIds", checked_contract_ids(contract_ids, "contract_ids")
    else:
        key, ids = "productIds", checked_contract_ids(product_ids, "product_ids")
    if not ids:
        return []
    params = {key: ",".join(ids)}
    items = yield from futures_pages(state, CONTRACTS_URL, params=params)
    return [build(FuturesContract, item) for item in items]


def _read_quotes(
    state: ClientState, ids: list[str]
) -> Routine[list[FuturesQuote | UnknownContract]]:
    """Read the quotes of ``ids`` in one request, matched to them by id.

    Raises:
        UnexpectedResponseError: The answer has no ``data`` list, an item holds no quote, a
            quote names no id or an id not asked, or two quotes name one id.
    """
    params = {"ids": ",".join(ids)}
    answer = yield from futures_get(state, QUOTES_URL, params=params)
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
        UnknownContractError: As ``read_quote_by_id`` raises it: Robinhood answers 404,
            chained, or with no quote for the id, with no cause.
        UnexpectedResponseError: The answer has no ``data`` list, an item holds no quote, a
            quote names no id or an id not asked, or two quotes name one id.
        TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
        ValueError: As ``checked_identifier`` raises it; nothing is sent.
    """
    return (yield from read_quote_by_id(state, _read_quotes, contract_id, product=PRODUCT))


def read_futures_quote_by_symbol(state: ClientState, symbol: object) -> Routine[FuturesQuote]:
    """Look the contract ``symbol`` names up, then read its quote by its id.

    Raises:
        UnknownContractError: With ``symbol`` set, trimmed and upper-cased. When no contract
            has the symbol, ``contract_id`` is ``None``; when the contract found has no
            quote, ``contract_id`` is its id and the message says it has no quote. A 404 is
            chained as the ``__cause__``.
        IncompleteResponseError: The contract found has no id.
        UnexpectedResponseError: As ``read_futures_contract`` and
            ``read_futures_quote_by_id`` raise it.
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: As ``checked_identifier`` raises it; nothing is sent.
    """
    sent = checked_symbol(symbol)
    contract = yield from read_futures_contract(state, sent)
    try:
        # ``_contract`` has raised for a contract with no id, so ``contract.id`` is set.
        return (yield from read_futures_quote_by_id(state, contract.id))
    except UnknownContractError as missing:
        raise UnknownContractError(
            product=PRODUCT, symbol=sent, contract_id=missing.contract_id, quote_missing=True
        ) from missing.__cause__


def read_futures_quotes_by_id(
    state: ClientState, contract_ids: ContractIds
) -> Routine[list[FuturesQuote | UnknownContract]]:
    """Read the quotes of every distinct id of ``contract_ids``, in one request.

    No limit on the ids of one request and no pages are known, so one request carries
    them all. ``[]`` asked sends nothing.

    Raises:
        UnexpectedResponseError: The answer has no ``data`` list, an item holds no quote, a
            quote names no id or an id not asked, or two quotes name one id.
        TypeError: ``contract_ids`` isn't a ``str`` or an iterable of ``str``; nothing is sent.
        ValueError: As ``checked_identifier`` raises it; nothing is sent.
    """
    ids = checked_contract_ids(contract_ids)
    if not ids:
        return []
    return (yield from _read_quotes(state, ids))


def read_futures_positions(
    state: ClientState, account: FuturesAccount
) -> Routine[list[FuturesPosition]]:
    """Read every page of ``account``'s positions, each as Robinhood sends it.

    No quantity field is shown, so none is filtered on.

    Raises:
        IncompleteResponseError: ``account`` has no id; nothing is sent.
        UnexpectedResponseError: As ``paginate`` raises it.
    """
    url = account_url(account.id, "positions/", product=PRODUCT)
    items = yield from futures_pages(state, url)
    return [build(FuturesPosition, item) for item in items]


def read_futures_orders(state: ClientState, account: FuturesAccount) -> Routine[list[FuturesOrder]]:
    """Read every order of ``account``, complete or raising, in Robinhood's order.

    Each page after the first sends the previous page's ``next`` cursor back as ``cursor``,
    beside ``contractType=OUTRIGHT``. There is no open-only flag: Robinhood's ``orderState``
    filter is known, but not which states are open.

    Raises:
        IncompleteResponseError: ``account`` has no id; nothing is sent.
        UnexpectedResponseError: A page can't be read, or its ``next`` isn't a cursor; also as
            ``paginate`` raises it.
    """
    url = account_url(account.id, "orders", product=PRODUCT)
    items = yield from futures_pages(
        state, url, params={"contractType": "OUTRIGHT"}, cursor_param="cursor"
    )
    return [build(FuturesOrder, item) for item in items]


def read_futures_pnl(state: ClientState, account: FuturesAccount) -> Routine[FuturesPnl]:
    """Read ``account``'s profit, loss and cost basis, as Robinhood sends it.

    Raises:
        IncompleteResponseError: ``account`` has no id; nothing is sent.
        UnexpectedResponseError: As ``request`` raises it.
        UnreadableFieldError: The answer isn't an object.
    """
    url = account_url(account.id, "pnl_cost_basis", product=PRODUCT)
    answer = yield from futures_get(state, url)
    return build(FuturesPnl, answer)


def read_login_futures_positions(state: ClientState) -> Routine[list[FuturesPosition]]:
    """Read the login's futures positions; ``[]``, after the accounts read alone, with no account."""
    account = yield from resolve_futures_account(state)
    return [] if account is None else (yield from read_futures_positions(state, account))


def read_login_futures_orders(state: ClientState) -> Routine[list[FuturesOrder]]:
    """Read the login's futures orders; ``[]``, after the accounts read alone, with no account."""
    account = yield from resolve_futures_account(state)
    return [] if account is None else (yield from read_futures_orders(state, account))


def read_login_futures_pnl(state: ClientState) -> Routine[FuturesPnl | None]:
    """Read the login's futures P&L; ``None``, after the accounts read alone, with no account."""
    account = yield from resolve_futures_account(state)
    return None if account is None else (yield from read_futures_pnl(state, account))
