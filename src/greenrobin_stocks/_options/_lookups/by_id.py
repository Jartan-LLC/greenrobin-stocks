"""The option lookups by id: one read of ``options/instruments/<id>/``.

``option_for_id`` serves the reads, and ``option_for_order_by_id`` the orders.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import check_instrument_id
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups.errors import InactiveOptionError, OptionNotFoundError
from greenrobin_stocks._options._lookups.models import FoundOption, OptionInstrument
from greenrobin_stocks._options._lookups.search import is_active
from greenrobin_stocks._options._lookups.urls import option_instrument_url
from greenrobin_stocks._request import (
    IncompleteResponseError,
    JSONValue,
    RequestRefusedError,
    UnexpectedResponseError,
    request,
)

_NOT_FOUND = 404


def _read(state: ClientState, url: str) -> Routine[tuple[bool, JSONValue | None]]:
    """GET ``url``: ``(True, answer)``, or ``(False, None)`` when Robinhood answers 404."""
    try:
        answer = yield from request(state, "GET", url)
    except RequestRefusedError as error:
        if error.status != _NOT_FOUND:
            raise
        return False, None
    return True, answer


def option_for_id(state: ClientState, option_id: str) -> Routine[FoundOption]:
    """Read one option by its id, with one request.

    Args:
        state: The client's state.
        option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case; sent
            lower-cased.

    Returns:
        The found option: the record, with its ``id`` and ``url``.

    Raises:
        TypeError: ``option_id`` isn't a ``str``; nothing is sent.
        ValueError: ``option_id`` isn't in id form; nothing is sent.
        OptionNotFoundError: Robinhood answers 404 for the id.
        UnexpectedResponseError: The answer is the record of another option; its ``body``
            is the answer and its ``status`` ``None``.
        IncompleteResponseError: The record has no ``id`` or no ``url``.
        UnreadableFieldError: The answer isn't an object, or a field can't be read.
        RequestFailedError: Any other request failure.
    """
    sent = check_instrument_id(option_id, argument="option_id")
    return (yield from _option_for_checked_id(state, sent))


def option_for_order_by_id(
    state: ClientState, option_id: object, *, opening: bool
) -> Routine[FoundOption]:
    """Read one option by its id for an order, refusing an inactive one when opening.

    The read and its checks are ``option_for_id``'s. A close skips the ``state`` check, for
    Robinhood to decide.

    Args:
        state: The client's state.
        option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case; sent
            lower-cased. Any type is taken, and one other than ``str`` refused.
        opening: Whether the order or leg opens a position.

    Returns:
        The found option, as ``option_for_id`` returns it.

    Raises:
        TypeError: As ``option_for_id`` raises it.
        ValueError: As ``option_for_id`` raises it.
        OptionNotFoundError: As ``option_for_id`` raises it.
        UnexpectedResponseError: As ``option_for_id`` raises it.
        IncompleteResponseError: As ``option_for_id`` raises it, or, when opening, the
            record has no ``state``.
        InactiveOptionError: When opening, the option's ``state`` isn't ``"active"``.
        UnreadableFieldError: As ``option_for_id`` raises it.
        RequestFailedError: As ``option_for_id`` raises it.
    """
    sent = check_instrument_id(option_id, argument="option_id")
    found = yield from _option_for_checked_id(state, sent)
    if not opening:
        return found
    option = found.option
    if option.state is None:
        raise IncompleteResponseError("state", subject=sent)
    if not is_active(option):
        raise InactiveOptionError(sent, option.state)
    return found


def _option_for_checked_id(state: ClientState, sent: str) -> Routine[FoundOption]:
    """Read the option of the checked id ``sent``, as ``option_for_id`` documents."""
    url = option_instrument_url(sent)
    found, answer = yield from _read(state, url)
    if not found:
        # Raised outside the except block, so the refusal is neither cause nor context.
        raise OptionNotFoundError(option_id=sent)
    option = build(OptionInstrument, answer)
    if option.id is None:
        raise IncompleteResponseError("id", subject=sent)
    # The record of another option would have an order built on the wrong contract.
    if option.id.lower() != sent:
        raise UnexpectedResponseError(
            method="GET", url=url, body=answer, detail="the record of another option"
        )
    if option.url is None:
        raise IncompleteResponseError("url", subject=sent)
    return FoundOption(option, option.id, option.url)
