"""Live read cases of the options slot: chains, option lookups, market data and positions.

The option reads stay on one expiration's options, not the underlying's whole chain:
``find_tradable_options`` asks for the first expiration date of ``get_chains``'s chain,
and every read of one option takes its contract from the first option found. The slot
has no method the suite never calls.
"""

from typing import TypeVar, cast

from greenrobin_stocks import OptionChain, OptionInstrument
from tests.integration.registry import CaseContext, NeverCall, ReadCase

UNDERLYING = "AAPL"

_CHAINS = "get_chains"
_OPTIONS = "find_tradable_options"

_T = TypeVar("_T")


def _given(value: _T | None) -> _T:
    # A None field still reaches the method, whose own argument check fails the case.
    return cast("_T", value)


def _first_expiration(ctx: CaseContext) -> str:
    """Return the chain's first expiration date as text; raise ``TypeError`` for another shape."""
    if not isinstance(ctx.source_value, OptionChain):
        raise TypeError("the source's value is not an OptionChain")
    if not ctx.source_value.expiration_dates:
        # Without a date the search would read the whole chain.
        raise TypeError("the source's chain lists no expiration date")
    return ctx.source_value.expiration_dates[0].isoformat()


def _option(ctx: CaseContext) -> OptionInstrument:
    """Return the first item of the source's list; raise ``TypeError`` for another shape."""
    value = ctx.source_value
    if not isinstance(value, list):
        raise TypeError("the source's value is not a list")
    first = cast("list[object]", value)[0]
    if not isinstance(first, OptionInstrument):
        raise TypeError("the source's first item is not an OptionInstrument")
    return first


def _expiration(option: OptionInstrument) -> str:
    date = option.expiration_date
    return _given(None if date is None else date.isoformat())


def _instrument_data(ctx: CaseContext) -> object:
    o = _option(ctx)
    return ctx.client.get_option_instrument_data(
        _given(o.chain_symbol), _expiration(o), _given(o.strike_price), _given(o.type)
    )


def _market_data(ctx: CaseContext) -> object:
    o = _option(ctx)
    return ctx.client.get_option_market_data(
        _given(o.chain_symbol), _expiration(o), _given(o.strike_price), _given(o.type)
    )


def _historicals(ctx: CaseContext) -> object:
    o = _option(ctx)
    return ctx.client.get_option_historicals(
        _given(o.chain_symbol), _expiration(o), _given(o.strike_price), _given(o.type)
    )


def _by_expiration(ctx: CaseContext) -> object:
    o = _option(ctx)
    return ctx.client.find_options_by_expiration(
        _given(o.chain_symbol), _expiration(o), option_type=o.type
    )


def _by_strike(ctx: CaseContext) -> object:
    o = _option(ctx)
    return ctx.client.find_options_by_strike(
        _given(o.chain_symbol), _given(o.strike_price), option_type=o.type
    )


def _by_expiration_and_strike(ctx: CaseContext) -> object:
    o = _option(ctx)
    return ctx.client.find_options_by_expiration_and_strike(
        _given(o.chain_symbol), _expiration(o), _given(o.strike_price), option_type=o.type
    )


def _by_profitability(ctx: CaseContext) -> object:
    o = _option(ctx)
    return ctx.client.find_options_by_specific_profitability(
        _given(o.chain_symbol),
        expiration_date=_expiration(o),
        strike_price=o.strike_price,
        option_type=o.type,
    )


CASES: tuple[ReadCase, ...] = (
    ReadCase(_CHAINS, lambda ctx: ctx.client.get_chains(UNDERLYING)),
    ReadCase(
        _OPTIONS,
        lambda ctx: ctx.client.find_tradable_options(
            UNDERLYING, expiration_date=_first_expiration(ctx)
        ),
        source=_CHAINS,
    ),
    ReadCase(
        "get_option_instrument_data_by_id",
        lambda ctx: ctx.client.get_option_instrument_data_by_id(_given(_option(ctx).id)),
        source=_OPTIONS,
    ),
    ReadCase(
        "get_option_market_data_by_id",
        lambda ctx: ctx.client.get_option_market_data_by_id(_given(_option(ctx).id)),
        source=_OPTIONS,
    ),
    ReadCase("get_option_instrument_data", _instrument_data, source=_OPTIONS),
    ReadCase("get_option_market_data", _market_data, source=_OPTIONS),
    ReadCase("get_option_historicals", _historicals, source=_OPTIONS),
    ReadCase("find_options_by_expiration", _by_expiration, source=_OPTIONS),
    ReadCase("find_options_by_strike", _by_strike, source=_OPTIONS),
    ReadCase("find_options_by_expiration_and_strike", _by_expiration_and_strike, source=_OPTIONS),
    ReadCase("find_options_by_specific_profitability", _by_profitability, source=_OPTIONS),
    ReadCase("get_aggregate_positions", lambda ctx: ctx.client.get_aggregate_positions()),
    ReadCase("get_aggregate_open_positions", lambda ctx: ctx.client.get_aggregate_open_positions()),
    ReadCase("get_all_option_positions", lambda ctx: ctx.client.get_all_option_positions()),
    ReadCase("get_open_option_positions", lambda ctx: ctx.client.get_open_option_positions()),
)

NEVER_CALL: tuple[NeverCall, ...] = ()
