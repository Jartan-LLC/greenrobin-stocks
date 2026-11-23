"""The one routine that reads option market data, for many options in few requests.

Market data goes out in batches of instrument URLs, each built from the option's id, so
no option record is read just to learn its URL. Each entry is matched to its option by the
id it names, and an option asked for with no entry fails the whole call, so no option's data
is dropped silently.

Robinhood answers ``null`` in an option's place while it has no market data for the
option, such as one listed ahead of its issue date. A ``null`` names no id, so it is matched
by position: the answer lists its entries in the order the options were asked, and the
position is trusted only when the answer has exactly one entry per id asked. The option then
gets no quote. With any other count a ``null`` is ignored, and its option fails the call as
one with no entry. A ``null`` out of place can't give a wrong result silently: on an option
that also has an entry naming it, it is a second entry for that option; on any other, it
leaves the option it stands for with no entry. Two ``null`` entries trading places give the
same result.
"""

from collections.abc import Mapping, Sequence
from typing import cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups import OptionNotFoundError, option_instrument_url
from greenrobin_stocks._options._quotes.models import OptionQuote
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, request

OPTION_MARKET_DATA = "https://api.robinhood.com/marketdata/options/"
# The most instrument URLs one request carries: pyhood (https://github.com/jamestford/pyhood)
# reports Robinhood refusing a longer list. Unverified against Robinhood.
MARKET_DATA_BATCH = 17


def quotes_for_options(
    state: ClientState, option_ids: Sequence[str]
) -> Routine[list[OptionQuote | None]]:
    """Read the market data of each option, at most ``MARKET_DATA_BATCH`` per request.

    Each distinct id is sent once, in the order first asked; the batches go out one after
    another, and none follows a batch that fails.

    Args:
        state: The client's state.
        option_ids: The options' ids, already checked.

    Returns:
        One quote per id given, in the order given; ``None`` for an option whose entry is
        a ``null`` matched by position; ``[]`` with no request for no id.

    Raises:
        UnexpectedResponseError: An answer isn't an object with a ``results`` list, or
            holds two entries for one option, a ``null`` matched by position counting as
            one; its ``body`` is the answer and its ``status`` ``None``.
        OptionNotFoundError: An answer has no entry for an option asked.
        UnreadableFieldError: An entry can't be read.
        RequestFailedError: A request failed.
    """
    distinct = list(dict.fromkeys(option_id.lower() for option_id in option_ids))
    quotes: dict[str, OptionQuote | None] = {}
    for start in range(0, len(distinct), MARKET_DATA_BATCH):
        chunk = distinct[start : start + MARKET_DATA_BATCH]
        instruments = ",".join(option_instrument_url(option_id) for option_id in chunk)
        answer = yield from request(
            state, "GET", OPTION_MARKET_DATA, params={"instruments": instruments}
        )
        quotes.update(_matched(chunk, answer))
    # A list in the order asked, not a mapping by id, so no caller lower-cases an id to look
    # its quote up; and not (option, quote) pairs, since the by-id read has only an id.
    return [quotes[option_id.lower()] for option_id in option_ids]


def _matched(chunk: Sequence[str], answer: JSONValue | None) -> dict[str, OptionQuote | None]:
    """Each option of ``chunk`` with its entry, by the rules in the module docstring.

    An entry for another option is ignored.
    """
    # Matching by id and matching by position share this body. With helpers handing back raw entries, the `item is None`
    # test would rest on _named_id skipping every null; with helpers building the quotes, a
    # malformed duplicate would raise UnreadableFieldError before it is found to be a second
    # entry.
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise _unexpected(answer, "no results list")
    items = cast("list[object]", results)
    found: dict[str, OptionQuote | None] = {}
    for item in items:
        option_id = _named_id(item)
        if option_id is None or option_id not in chunk:
            continue
        if option_id in found:
            raise _unexpected(answer, "two entries for one option")
        found[option_id] = build(OptionQuote, item)
    if len(items) == len(chunk):
        for option_id, item in zip(chunk, items, strict=True):
            if item is not None:
                continue
            if option_id in found:
                raise _unexpected(answer, "two entries for one option")
            found[option_id] = None
    for option_id in chunk:
        if option_id not in found:
            raise OptionNotFoundError(option_id=option_id)
    return found


def _named_id(item: object) -> str | None:
    """The id an entry names, lower-cased; ``None`` for a ``null`` or one naming none."""
    if not isinstance(item, Mapping):
        return None
    option_id = cast("Mapping[str, object]", item).get("instrument_id")
    return option_id.lower() if isinstance(option_id, str) else None


def _unexpected(answer: object, detail: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(method="GET", url=OPTION_MARKET_DATA, body=answer, detail=detail)
