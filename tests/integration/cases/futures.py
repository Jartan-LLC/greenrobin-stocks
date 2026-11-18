"""Read cases and never-call entries of the futures slot (CAP-018, #84).

Contract inputs never come from the account, so these cases run on a login without a
futures or event-contract account. ``FUTURES_SYMBOL`` is the public contract the finding
names (``ESZ26``, expiring 2026-12-18; after that, the next contract's symbol in the same
form): the lookup reads it, the listing reads its product's contracts, and the id reads
take theirs from the listing. The finding names no public event-contract id (ids come from
Robinhood's public prediction-markets page when it is read), so ``EVENT_CONTRACT_IDS`` is
empty: the batched case then reads ``[]`` with nothing sent, and the single case reports
``skipped: nothing to read`` through it.

The account reads take no input. On a login without the product they report ``None`` or a
count of 0 (operator ruling R-50 item 1), the answer the read-only capture showed (R-68).
"""

from typing import TypeVar, cast

from greenrobin_stocks._futures._reads.event_contract_models import EventContractQuote
from greenrobin_stocks._futures._reads.futures_models import FuturesContract
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase

FUTURES_SYMBOL = "ESZ26"
EVENT_CONTRACT_IDS: tuple[str, ...] = ()

_M = TypeVar("_M")


def _first(value: object, model: type[_M]) -> _M:
    """Return a source's first item (or the source itself), checked to be a ``model``."""
    item = cast("list[object]", value)[0] if isinstance(value, list) else value
    if not isinstance(item, model):
        raise TypeError(f"the source holds no {model.__name__}")
    return item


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
    _first(ctx.source_value, FuturesContract)
    contracts = cast("list[FuturesContract]", ctx.source_value)
    return ctx.client.get_futures_quotes_by_id([cast("str", c.id) for c in contracts])


def _event_contract_quote_by_id(ctx: CaseContext) -> object:
    found = _first(ctx.source_value, EventContractQuote)
    return ctx.client.get_event_contract_quote_by_id(cast("str", found.instrument_id))


CASES = (
    ReadCase("get_futures_contract", lambda ctx: ctx.client.get_futures_contract(FUTURES_SYMBOL)),
    ReadCase("get_futures_quote", lambda ctx: ctx.client.get_futures_quote(FUTURES_SYMBOL)),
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
