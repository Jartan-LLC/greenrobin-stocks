"""The quote reads' shared steps: a quotes answer's payloads, matched to the ids sent.

Both products read quotes by id, one request for any number of ids; a read of one id
reduces the batch to its single quote here. A read of one quote, or of one contract, turns a
404 into ``UnknownContractError`` through ``unknown_on_not_found``.
"""

from collections.abc import Callable, Iterable, Sequence
from typing import TypeVar

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._reads.checks import checked_contract_id
from greenrobin_stocks._futures._reads.errors import (
    Product,
    UnknownContract,
    UnknownContractError,
)
from greenrobin_stocks._request import JSONValue, RequestRefusedError, UnexpectedResponseError

_Q = TypeVar("_Q")
_T = TypeVar("_T")

_NOT_FOUND = 404


def matched_by_id(
    asked: Sequence[str],
    quotes: Iterable[tuple[str | None, _Q]],
    *,
    product: Product,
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
                method="GET", url=url, body=body, detail="the quotes don't match the ids sent"
            )
        found[key] = quote
    return [found.get(i, UnknownContract(product, contract_id=i)) for i in asked]


def quote_payloads(
    answer: JSONValue, *, url: str, item_without_data_is_quote: bool = False
) -> list[JSONValue]:
    """Return the quotes of a quotes answer's ``data`` list, each its item's ``data``.

    A ``null`` item, or an item whose ``data`` is ``null``, is how Robinhood reports a
    contract it has no quote for, so the item is left out and the contract gets its
    ``UnknownContract``.

    Args:
        answer: The decoded answer.
        url: The URL it was read from, for the error.
        item_without_data_is_quote: Whether an item without a ``data`` key is the quote itself,
            as an event-contract quote item may be.

    Raises:
        UnexpectedResponseError: The answer has no ``data`` list, or an item holds no quote.
    """
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(data, list):
        raise UnexpectedResponseError(
            method="GET", url=url, body=answer, detail="the answer has no data list"
        )
    quotes: list[JSONValue] = []
    for item in data:
        if item is None:
            continue
        if not isinstance(item, dict):
            raise _holds_no_quote(url, answer)
        if "data" in item:
            inner = item["data"]
        elif item_without_data_is_quote:
            inner = item
        else:
            raise _holds_no_quote(url, answer)
        if inner is None:
            continue
        if not isinstance(inner, dict):
            raise _holds_no_quote(url, answer)
        quotes.append(inner)
    return quotes


def _holds_no_quote(url: str, answer: JSONValue) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="GET", url=url, body=answer, detail="a data item holds no quote"
    )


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


def read_quote_by_id(
    state: ClientState,
    read_quotes: Callable[[ClientState, list[str]], Routine[list[_Q | UnknownContract]]],
    contract_id: object,
    *,
    product: Product,
) -> Routine[_Q]:
    """Read the quote of the contract with ``contract_id``, trimmed and lower-cased.

    Args:
        state: The client's state.
        read_quotes: The product's batched quote read, sent here with the one id.
        contract_id: The caller's ``contract_id``.
        product: The product, for the error.

    Raises:
        UnknownContractError: Robinhood answers 404, saying no contract has the id, with the
            404 chained as the ``__cause__``; or with no quote for the id, saying no quote
            was found, with no cause.
        UnexpectedResponseError: As ``read_quotes`` raises it: the answer has no ``data``
            list, an item holds no quote, a quote names an id not asked, or two quotes name
            one id.
        TypeError: ``contract_id`` isn't a ``str``; nothing is sent.
        ValueError: As ``checked_contract_id`` raises it; nothing is sent.
    """
    sent = checked_contract_id(contract_id)
    not_found = UnknownContractError(product=product, contract_id=sent)
    (entry,) = yield from unknown_on_not_found(read_quotes(state, [sent]), not_found)
    if isinstance(entry, UnknownContract):
        raise UnknownContractError(product=product, contract_id=sent, quote_missing=True)
    return entry
