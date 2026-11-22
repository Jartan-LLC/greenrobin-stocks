"""Read cases and never-call entries of the futures area (#84).

Contract inputs never come from the account, so these cases run on a login without a
futures or event-contract account. The futures symbol is the front quarterly E-mini S&P 500
contract on the day the case runs, as ``futures_symbol`` works it out, so the symbol reads
never name an expired contract: the lookup reads it, the listing reads its product's
contracts, the contract-by-id read takes its id from the lookup, and the quote-by-id reads
take theirs from the listing.

No public event-contract id is known in advance (ids come from Robinhood's public
prediction-markets page when it is read), so ``EVENT_CONTRACT_IDS`` is empty: the batched
case then reads ``[]`` with nothing sent, and the single case reports
``skipped: nothing to read`` through it.

The account reads take no input, so they also run on a login without the product. There
they check that the read answers rather than raising, and report ``None`` or a count of 0.
"""

import datetime
from typing import TypeVar, cast

from greenrobin_stocks._futures._reads.event_contract_models import EventContractQuote
from greenrobin_stocks._futures._reads.futures_models import FuturesContract
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase

EVENT_CONTRACT_IDS: tuple[str, ...] = ()

# The quarterly contract months, by their futures month codes.
_QUARTERS = {3: "H", 6: "M", 9: "U", 12: "Z"}
# The cases move to the next contract this long before expiry, never reading one about to expire.
_ROLL = datetime.timedelta(days=7)
_FRIDAY = 4
_THIRD_WEEK = datetime.timedelta(days=14)

_M = TypeVar("_M")


def _today() -> datetime.date:
    # The local date, as date.today() gives it, from a timezone-aware clock reading.
    return datetime.datetime.now(datetime.UTC).astimezone().date()


def _third_friday(year: int, month: int) -> datetime.date:
    first = datetime.date(year, month, 1)
    return first + datetime.timedelta(days=(_FRIDAY - first.weekday()) % 7) + _THIRD_WEEK


def futures_symbol(today: datetime.date) -> str:
    """Return the front quarterly E-mini S&P 500 contract's symbol on ``today``, as ``ESZ26``.

    A quarterly contract expires on the third Friday of its month; the front one is the first
    that expires more than a week after ``today``.
    """
    year, month = today.year, today.month
    while month not in _QUARTERS or _third_friday(year, month) - today <= _ROLL:
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return f"ES{_QUARTERS[month]}{year % 100:02d}"


def _items(value: object, model: type[_M]) -> list[_M]:
    """Return a source's items (or the source itself, alone), each checked to be a ``model``."""
    items = cast("list[object]", value) if isinstance(value, list) else [value]
    if not items:
        raise TypeError(f"the source holds no {model.__name__}")
    checked = [item for item in items if isinstance(item, model)]
    if len(checked) < len(items):
        raise TypeError(f"the source holds an item that isn't a {model.__name__}")
    return checked


def _first(value: object, model: type[_M]) -> _M:
    """Return a source's first item (or the source itself), as ``_items`` checks it."""
    return _items(value, model)[0]


# A missing id is passed on below, and the method's own check fails the case.
def _contract_by_id(ctx: CaseContext) -> object:
    contract = _first(ctx.source_value, FuturesContract)
    return ctx.client.get_futures_contract_by_id(cast("str", contract.id))


def _contracts(ctx: CaseContext) -> object:
    contract = _first(ctx.source_value, FuturesContract)
    return ctx.client.get_futures_contracts(product_ids=cast("str", contract.productId))


def _quote_by_id(ctx: CaseContext) -> object:
    contract = _first(ctx.source_value, FuturesContract)
    return ctx.client.get_futures_quote_by_id(cast("str", contract.id))


def _quotes_by_id(ctx: CaseContext) -> object:
    contracts = _items(ctx.source_value, FuturesContract)
    return ctx.client.get_futures_quotes_by_id([cast("str", c.id) for c in contracts])


def _event_contract_quote_by_id(ctx: CaseContext) -> object:
    found = _first(ctx.source_value, EventContractQuote)
    return ctx.client.get_event_contract_quote_by_id(cast("str", found.instrument_id))


CASES = (
    ReadCase(
        "get_futures_contract",
        lambda ctx: ctx.client.get_futures_contract(futures_symbol(_today())),
    ),
    ReadCase(
        "get_futures_quote", lambda ctx: ctx.client.get_futures_quote(futures_symbol(_today()))
    ),
    ReadCase("get_futures_contract_by_id", _contract_by_id, source="get_futures_contract"),
    ReadCase("get_futures_contracts", _contracts, source="get_futures_contract"),
    ReadCase("get_futures_quote_by_id", _quote_by_id, source="get_futures_contracts"),
    ReadCase("get_futures_quotes_by_id", _quotes_by_id, source="get_futures_contracts"),
    ReadCase(
        "get_event_contract_quotes_by_id",
        lambda ctx: ctx.client.get_event_contract_quotes_by_id(EVENT_CONTRACT_IDS),
    ),
    ReadCase(
        "get_event_contract_quote_by_id",
        _event_contract_quote_by_id,
        source="get_event_contract_quotes_by_id",
    ),
    ReadCase("load_futures_profile", lambda ctx: ctx.client.load_futures_profile()),
    ReadCase("get_open_futures_positions", lambda ctx: ctx.client.get_open_futures_positions()),
    ReadCase("get_all_futures_orders", lambda ctx: ctx.client.get_all_futures_orders()),
    ReadCase("get_futures_pnl", lambda ctx: ctx.client.get_futures_pnl()),
    ReadCase("load_event_contract_profile", lambda ctx: ctx.client.load_event_contract_profile()),
    ReadCase(
        "get_open_event_contract_positions",
        lambda ctx: ctx.client.get_open_event_contract_positions(),
    ),
    ReadCase(
        "get_all_event_contract_orders", lambda ctx: ctx.client.get_all_event_contract_orders()
    ),
)

NEVER_CALL: tuple[NeverCall, ...] = (NeverCall("cancel_futures_order", Kind.ORDER),)
