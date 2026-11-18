"""The event-contract read routines and their URL.

The quote reads take contract ids only: the finding shows no lookup, listing or symbol
form for event contracts, so no routine reads a contract (operator ruling R-67 item 2).
Each read is a routine over a client's ``ClientState``; the argument checks run before its
first request, and no routine logs, retries or remembers an answer.

The URL and answer shape rest on the ``#### quote`` entry under ``## Event contracts`` of
``specs/release-4.0.0/futures-and-event-contracts.md``.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._reads.errors import (
    ContractIds,
    UnknownContract,
    UnknownContractError,
    checked_contract_id,
    checked_contract_ids,
    matched_by_id,
    quote_payloads,
)
from greenrobin_stocks._futures._reads.event_contract_models import EventContractQuote
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import RequestRefusedError, request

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
