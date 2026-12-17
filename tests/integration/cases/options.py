"""Live read cases of the options area: chains, option lookups, market data, positions and events.

The option reads stay on one expiration's options, not the underlying's whole chain:
``find_tradable_options`` asks for the first expiration date of ``get_chains``'s chain,
and every read of one option takes its contract from the first option found. Every public
method of the area only reads, so ``NEVER_CALL`` is empty.
"""

from typing import Literal, cast

from greenrobin_stocks import OptionChain, OptionInstrument
from tests.integration.cases import first, given
from tests.integration.registry import CaseContext, NeverCall, ReadCase

UNDERLYING = "AAPL"

_CHAINS = "get_chains"
_OPTIONS = "find_tradable_options"


def _first_expiration(ctx: CaseContext) -> str:
    """Return the chain's first expiration date as text; raise ``TypeError`` for another shape."""
    if not isinstance(ctx.source_value, OptionChain):
        raise TypeError("the source's value is not an OptionChain")
    if not ctx.source_value.expiration_dates:
        # Without a date the search would read the whole chain.
        raise TypeError("the source's chain lists no expiration date")
    return ctx.source_value.expiration_dates[0].isoformat()


def _expiration(option: OptionInstrument) -> str:
    date = option.expiration_date
    return given(None if date is None else date.isoformat())


def _option_type(option: OptionInstrument) -> Literal["call", "put"] | None:
    """The option's type as the reads' annotation names it; the model types it ``str``."""
    return cast('Literal["call", "put"] | None', option.type)


def _instrument_data(ctx: CaseContext) -> object:
    o = first(ctx.source_value, OptionInstrument)
    return ctx.client.get_option_instrument_data(
        given(o.chain_symbol), _expiration(o), given(o.strike_price), given(_option_type(o))
    )


def _market_data(ctx: CaseContext) -> object:
    o = first(ctx.source_value, OptionInstrument)
    return ctx.client.get_option_market_data(
        given(o.chain_symbol), _expiration(o), given(o.strike_price), given(_option_type(o))
    )


def _historicals(ctx: CaseContext) -> object:
    o = first(ctx.source_value, OptionInstrument)
    return ctx.client.get_option_historicals(
        given(o.chain_symbol), _expiration(o), given(o.strike_price), given(_option_type(o))
    )


def _by_expiration(ctx: CaseContext) -> object:
    o = first(ctx.source_value, OptionInstrument)
    return ctx.client.find_options_by_expiration(
        given(o.chain_symbol), _expiration(o), option_type=_option_type(o)
    )


def _by_strike(ctx: CaseContext) -> object:
    o = first(ctx.source_value, OptionInstrument)
    return ctx.client.find_options_by_strike(
        given(o.chain_symbol), given(o.strike_price), option_type=_option_type(o)
    )


def _by_expiration_and_strike(ctx: CaseContext) -> object:
    o = first(ctx.source_value, OptionInstrument)
    return ctx.client.find_options_by_expiration_and_strike(
        given(o.chain_symbol), _expiration(o), given(o.strike_price), option_type=_option_type(o)
    )


def _by_profitability(ctx: CaseContext) -> object:
    o = first(ctx.source_value, OptionInstrument)
    return ctx.client.find_options_by_specific_profitability(
        given(o.chain_symbol),
        expiration_date=_expiration(o),
        strike_price=o.strike_price,
        option_type=_option_type(o),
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
        lambda ctx: ctx.client.get_option_instrument_data_by_id(
            given(first(ctx.source_value, OptionInstrument).id)
        ),
        source=_OPTIONS,
    ),
    ReadCase(
        "get_option_market_data_by_id",
        lambda ctx: ctx.client.get_option_market_data_by_id(
            given(first(ctx.source_value, OptionInstrument).id)
        ),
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
    ReadCase("get_events", lambda ctx: ctx.client.get_events(UNDERLYING)),
)

NEVER_CALL: tuple[NeverCall, ...] = ()
