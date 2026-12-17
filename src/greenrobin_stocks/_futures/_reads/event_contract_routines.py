"""The event-contract read routines, their URLs, and the account.

The quote reads take contract ids only: no known Robinhood endpoint looks up, lists or
takes a symbol for event contracts, so no routine reads a contract.

Each read is a routine over a client's ``ClientState``; the argument checks run before its
first request, and no routine logs, remembers an answer or adds a retry of its own.

Only Robinhood's futures requests are known to carry the ``Rh-Contract-Protected`` header,
so these send none.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._reads.accounts import ACCOUNTS_URL, account_url, product_account
from greenrobin_stocks._futures._reads.checks import ContractIds, checked_contract_ids
from greenrobin_stocks._futures._reads.errors import Product, UnknownContract
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractAccount,
    EventContractOrder,
    EventContractPosition,
    EventContractQuote,
)
from greenrobin_stocks._futures._reads.quotes import matched_by_id, quote_payloads, read_quote_by_id
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import paginate, request

PRODUCT: Product = "event contracts"
QUOTES_URL = "https://api.robinhood.com/marketdata/event/contract/quotes/v1/"


def _read_quotes(
    state: ClientState, ids: list[str]
) -> Routine[list[EventContractQuote | UnknownContract]]:
    """Read the quotes of ``ids`` in one request, matched to them by id.

    Raises:
        UnexpectedResponseError: The answer has no ``data`` list, an item holds no quote, a
            quote names no id or an id not asked, or two quotes name one id.
    """
    answer = yield from request(state, "GET", QUOTES_URL, params={"ids": ",".join(ids)})
    payloads = quote_payloads(answer, url=QUOTES_URL, item_without_data_is_quote=True)
    quotes = [build(EventContractQuote, payload) for payload in payloads]
    return matched_by_id(
        ids,
        ((quote.instrument_id, quote) for quote in quotes),
        product=PRODUCT,
        url=QUOTES_URL,
        body=answer,
    )


def read_event_contract_quote_by_id(
    state: ClientState, contract_id: object
) -> Routine[EventContractQuote]:
    """Read the quote of the event contract with ``contract_id``, trimmed and lower-cased.

    Raises:
        UnknownContractError: As ``read_quote_by_id`` raises it: Robinhood answers 404,
            chained, or with no quote for the id, with no cause.
        UnexpectedResponseError: The answer has no ``data`` list, an item holds no quote, a
            quote names no id or an id not asked, or two quotes name one id.
        TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
        ValueError: As ``checked_identifier`` raises it; nothing is sent.
    """
    return (yield from read_quote_by_id(state, _read_quotes, contract_id, product=PRODUCT))


def read_event_contract_quotes_by_id(
    state: ClientState, contract_ids: ContractIds
) -> Routine[list[EventContractQuote | UnknownContract]]:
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


def resolve_event_contract_account(state: ClientState) -> Routine[EventContractAccount | None]:
    """Resolve the login's event-contract account.

    As ``resolve_futures_account``, for the one ``SWAP`` entry of the same accounts list; a
    ``FUTURES`` entry isn't taken for it, since no known source shows event contracts
    trading from a futures account. ``None`` when there is no such entry.

    Raises:
        UnexpectedResponseError: A page or an entry can't be read; also as ``paginate``
            raises it.
        MultipleProductAccountsError: The list holds more than one ``SWAP`` entry.
        UnreadableFieldError: The ``SWAP`` entry holds a value a field can't read.
    """
    entries = yield from paginate(state, ACCOUNTS_URL)
    entry = product_account(entries, product=PRODUCT)
    return None if entry is None else build(EventContractAccount, entry)


def read_event_contract_positions(
    state: ClientState, account: EventContractAccount
) -> Routine[list[EventContractPosition]]:
    """Read ``account``'s event-contract positions, with Robinhood's own query parameters.

    No pagination is known for this read; ``paginate`` reads any pages that appear, or
    raises.

    Raises:
        IncompleteResponseError: ``account`` has no id; nothing is sent.
        UnexpectedResponseError: As ``paginate`` raises it.
    """
    url = account_url(account.id, "positions", product=PRODUCT)
    params = {"contract_type": "EVENT_CONTRACT", "page_size": "200"}
    items = yield from paginate(state, url, params=params)
    return [build(EventContractPosition, item) for item in items]


def read_event_contract_orders(
    state: ClientState, account: EventContractAccount
) -> Routine[list[EventContractOrder]]:
    """Read every order of ``account``, complete or raising, in Robinhood's order.

    No open-order filter is known, so there is no open-only flag. No pagination is known
    either; ``paginate`` reads any pages that appear, or raises.

    Raises:
        IncompleteResponseError: ``account`` has no id; nothing is sent.
        UnexpectedResponseError: As ``paginate`` raises it.
    """
    url = account_url(account.id, "orders", product=PRODUCT)
    params = {"contract_type": "EVENT_CONTRACT", "page_size": "100"}
    items = yield from paginate(state, url, params=params)
    return [build(EventContractOrder, item) for item in items]


def read_login_event_contract_positions(
    state: ClientState,
) -> Routine[list[EventContractPosition]]:
    """Read the login's event-contract positions; ``[]``, after the accounts read alone, with no account."""
    account = yield from resolve_event_contract_account(state)
    return [] if account is None else (yield from read_event_contract_positions(state, account))


def read_login_event_contract_orders(state: ClientState) -> Routine[list[EventContractOrder]]:
    """Read the login's event-contract orders; ``[]``, after the accounts read alone, with no account."""
    account = yield from resolve_event_contract_account(state)
    return [] if account is None else (yield from read_event_contract_orders(state, account))
