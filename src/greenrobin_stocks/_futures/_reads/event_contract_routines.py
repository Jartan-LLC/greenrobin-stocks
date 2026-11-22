"""The event-contract read routines, their URLs, and the account.

The quote reads take contract ids only: no known Robinhood endpoint looks up, lists or
takes a symbol for event contracts, so no routine reads a contract.
Each read is a routine over a client's ``ClientState``; the argument checks run before its
first request, and no routine logs, retries or remembers an answer.

Only Robinhood's futures requests are known to carry the ``Rh-Contract-Protected`` header,
so these send none.
"""

from greenrobin_stocks._accounts import check_account_number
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
    """Read the quotes of ``ids`` in one request, matched to them by id."""
    answer = yield from request(state, "GET", QUOTES_URL, params={"ids": ",".join(ids)})
    # An item is the quote under its own ``data`` key, or the quote itself.
    payloads = quote_payloads(answer, url=QUOTES_URL, bare=True)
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
        UnknownContractError: Robinhood answers 404, or with no quote for the id.
        UnexpectedResponseError: The answer has no ``data`` list, holds a quote for another
            id, or two quotes.
        TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
        ValueError: ``contract_id`` is empty, holds ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.``
            or ``..``; nothing is sent.
    """
    return (yield from read_quote_by_id(state, _read_quotes, contract_id, product=PRODUCT))


def read_event_contract_quotes_by_id(
    state: ClientState, contract_ids: ContractIds
) -> Routine[list[EventContractQuote | UnknownContract]]:
    """Read the quotes of every distinct id of ``contract_ids``, in one request.

    No limit on the ids of one request and no pages are known, so one request carries
    them all. ``[]`` asked sends nothing.

    Raises:
        UnexpectedResponseError: The answer has no ``data`` list, holds a quote for an id
            not asked, or two for one id.
        TypeError: ``contract_ids`` isn't a ``str`` or an iterable of ``str``; nothing is sent.
        ValueError: An id is empty, holds ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or
            ``..``; nothing is sent.
    """
    ids = checked_contract_ids(contract_ids)
    if not ids:
        return []
    return (yield from _read_quotes(state, ids))


def resolve_event_contract_account(
    state: ClientState, account_number: str | None = None
) -> Routine[EventContractAccount | None]:
    """Resolve the login's event-contract account, or the one tied to ``account_number``.

    As ``resolve_futures_account``, for the ``SWAP`` entry of the same accounts list; a
    ``FUTURES`` entry isn't taken for it, since no known source shows event contracts
    trading from a futures account. ``None`` when there is no such entry.

    Raises:
        TypeError: ``account_number`` isn't ``None`` or a ``str``; nothing is sent.
        ValueError: ``account_number`` holds anything but ASCII letters and digits; nothing
            is sent.
        UnexpectedResponseError: A page or an entry can't be read; also as ``paginate``
            raises it.
    """
    number = None if account_number is None else check_account_number(account_number)
    entries = yield from paginate(state, ACCOUNTS_URL)
    entry = product_account(entries, account_type="SWAP", account_number=number)
    return None if entry is None else build(EventContractAccount, entry)


def read_event_contract_positions(
    state: ClientState, account: EventContractAccount
) -> Routine[list[EventContractPosition]]:
    """Read ``account``'s event-contract positions, with Robinhood's own query parameters.

    No pagination is known for this read: a ``next`` link is followed as the request path
    follows one, and any other ``next`` raises rather than leave pages unread.

    Raises:
        UnexpectedResponseError: ``account`` has no id, sending nothing; also as
            ``paginate`` raises it.
    """
    url = account_url(account.id, "positions", product=PRODUCT)
    params = {"contract_type": "EVENT_CONTRACT", "page_size": "200"}
    items = yield from paginate(state, url, params=params)
    return [build(EventContractPosition, item) for item in items]


def read_event_contract_orders(
    state: ClientState, account: EventContractAccount
) -> Routine[list[EventContractOrder]]:
    """Read every order of ``account``, complete or raising, in Robinhood's order.

    No open-order filter is known, so there is no open-only flag, and no pagination is
    known: paged as ``read_event_contract_positions`` is.

    Raises:
        UnexpectedResponseError: ``account`` has no id, sending nothing; also as
            ``paginate`` raises it.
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
