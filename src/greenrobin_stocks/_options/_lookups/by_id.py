"""The option lookup by id: one read of ``options/instruments/<id>/``."""

from collections.abc import Mapping

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError, check_instrument_id
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups.errors import OptionNotFoundError
from greenrobin_stocks._options._lookups.models import OptionInstrument
from greenrobin_stocks._options._lookups.urls import option_instrument_url
from greenrobin_stocks._request import JSONValue, RequestRefusedError, request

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


def option_for_id(state: ClientState, option_id: str) -> Routine[OptionInstrument]:
    """Read one option by its id, with one request.

    Args:
        state: The client's state.
        option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case; sent
            lower-cased.

    Returns:
        The option, with its ``id`` and ``url``.

    Raises:
        TypeError: ``option_id`` isn't a ``str``; nothing is sent.
        ValueError: ``option_id`` isn't in id form; nothing is sent.
        OptionNotFoundError: Robinhood answers 404 for the id.
        IncompleteResponseError: The answer isn't a record with an ``id`` and a ``url``,
            or is the record of another option.
        RequestFailedError: Any other request failure.
    """
    sent = check_instrument_id(option_id, argument="option_id")
    found, answer = yield from _read(state, option_instrument_url(sent))
    if not found:
        # Raised outside the except block, so the refusal is neither cause nor context.
        raise OptionNotFoundError(option_id=sent)
    if not isinstance(answer, Mapping):
        raise IncompleteResponseError("id", subject=sent)
    option = build(OptionInstrument, answer)
    # The record of another option would have an order built on the wrong contract.
    if option.id is None or option.id.lower() != sent:
        raise IncompleteResponseError("id", subject=sent)
    if option.url is None:
        raise IncompleteResponseError("url", subject=sent)
    return option
