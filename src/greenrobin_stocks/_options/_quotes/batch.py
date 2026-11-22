"""The one routine that reads option market data, for many options in few requests.

Market data goes out in batches of instrument URLs, each built from the option's id, so
no option record is read just to learn its URL. Each entry is matched to its option by the
id it names, never by its position, and an option asked for with no entry fails the whole
call, so no option's data is dropped silently.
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


def quotes_for_options(state: ClientState, option_ids: Sequence[str]) -> Routine[list[OptionQuote]]:
    """Read the market data of each option, at most ``MARKET_DATA_BATCH`` per request.

    Each distinct id is sent once, in the order first asked; the batches go out one after
    another, and none follows a batch that fails.

    Args:
        state: The client's state.
        option_ids: The options' ids, already checked.

    Returns:
        One quote per id given, in the order given; ``[]`` with no request for no id.

    Raises:
        UnexpectedResponseError: An answer isn't an object with a ``results`` list, or
            holds two entries for one option; its ``body`` is the answer and its ``status``
            ``None``.
        OptionNotFoundError: An answer has no entry for an option asked.
        UnreadableFieldError: An entry can't be read.
        RequestFailedError: A request failed.
    """
    distinct = list(dict.fromkeys(option_id.lower() for option_id in option_ids))
    quotes: dict[str, OptionQuote] = {}
    for start in range(0, len(distinct), MARKET_DATA_BATCH):
        chunk = distinct[start : start + MARKET_DATA_BATCH]
        instruments = ",".join(option_instrument_url(option_id) for option_id in chunk)
        answer = yield from request(
            state, "GET", OPTION_MARKET_DATA, params={"instruments": instruments}
        )
        quotes.update(_matched(chunk, answer))
    return [quotes[option_id.lower()] for option_id in option_ids]


def _matched(chunk: Sequence[str], answer: JSONValue | None) -> dict[str, OptionQuote]:
    """Each option of ``chunk`` with the entry naming it; an entry for another option is ignored."""
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise _unexpected(answer, "no results list")
    found: dict[str, OptionQuote] = {}
    for item in cast("list[object]", results):
        option_id = _named_id(item)
        if option_id is None or option_id not in chunk:
            continue
        if option_id in found:
            raise _unexpected(answer, "two entries for one option")
        found[option_id] = build(OptionQuote, item)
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
