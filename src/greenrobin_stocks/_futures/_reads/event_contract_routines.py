"""The event-contract read routines, their URLs, and the account (LI-002).

The quote reads take contract ids only: the finding shows no lookup, listing or symbol
form for event contracts, so no routine reads a contract (operator ruling R-67 item 2).
Each read is a routine over a client's ``ClientState``; the argument checks run before its
first request, and no routine logs, retries or remembers an answer.

Each URL and answer shape rests on its ``#### <surface>`` entry under ``## Event contracts``
of ``specs/release-4.0.0/futures-and-event-contracts.md``. The finding shows the
``Rh-Contract-Protected`` header on futures requests only, so these send none.
"""

from greenrobin_stocks._accounts import check_account_number
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._reads.errors import (
    ACCOUNTS_URL,
    ContractIds,
    UnknownContract,
    UnknownContractError,
    account_path_id,
    checked_contract_id,
    checked_contract_ids,
    matched_by_id,
    product_account,
    quote_payloads,
)
from greenrobin_stocks._futures._reads.event_contract_models import (
    EventContractAccount,
    EventContractOrder,
    EventContractPosition,
    EventContractQuote,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import RequestRefusedError, paginate, request

PRODUCT = "event contracts"
QUOTES_URL = "https://api.robinhood.com/marketdata/event/contract/quotes/v1/"

_NOT_FOUND = 404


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


def read_event_contract_quotes_by_id(
    state: ClientState, contract_ids: ContractIds
) -> Routine[list[EventContractQuote | UnknownContract]]:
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


def _account_url(account: EventContractAccount, tail: str) -> str:
    """Return an account-scoped URL; an account without a usable id raises, sending nothing."""
    account_id = account_path_id(account.id, product=PRODUCT)
    return f"https://api.robinhood.com/ceres/v1/accounts/{account_id}/{tail}"


def resolve_event_contract_account(
    state: ClientState, account_number: str | None = None
) -> Routine[EventContractAccount | None]:
    """Resolve the login's event-contract account, or the one tied to ``account_number`` (LD-4).

    As ``resolve_futures_account``, for the ``SWAP`` entry of the same accounts list; a
    ``FUTURES`` entry isn't taken for it, since the finding doesn't show event contracts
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
    """Read ``account``'s event-contract positions, sending the finding's parameters.

    The finding shows no pagination: a ``next`` link is followed as the request path
    follows one, and any other ``next`` raises rather than leave pages unread.

    Raises:
        UnexpectedResponseError: ``account`` has no id, sending nothing; also as
            ``paginate`` raises it.
    """
    url = _account_url(account, "positions")
    params = {"contract_type": "EVENT_CONTRACT", "page_size": "200"}
    items = yield from paginate(state, url, params=params)
    return [build(EventContractPosition, item) for item in items]


def read_event_contract_orders(
    state: ClientState, account: EventContractAccount
) -> Routine[list[EventContractOrder]]:
    """Read every order of ``account``, complete or raising, in Robinhood's order.

    The finding shows no open-order filter, so there is no open-only flag, and no
    pagination: paged as ``read_event_contract_positions`` is.

    Raises:
        UnexpectedResponseError: ``account`` has no id, sending nothing; also as
            ``paginate`` raises it.
    """
    url = _account_url(account, "orders")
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
