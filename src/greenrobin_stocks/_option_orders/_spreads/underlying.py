"""The leg-underlying rule: a leg named by id must be an option of the spread's underlying."""

from collections.abc import Sequence

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import instrument_for_symbol
from greenrobin_stocks._option_orders._placement import IdTarget
from greenrobin_stocks._option_orders._spreads.legs import LegTarget, SpreadLeg
from greenrobin_stocks._options import (
    FoundOption,
    NoTradableChainError,
    index_chain_ids,
    is_index_symbol,
)


def check_leg_underlyings(
    state: ClientState,
    symbol: str,
    legs: Sequence[SpreadLeg[LegTarget]],
    options: Sequence[FoundOption],
) -> Routine[None]:
    """Refuse a leg named by id whose option is not an option of the spread's underlying.

    A leg by id names its option without the spread's ``symbol``, so its found option's
    ``chain_id`` is checked against the chains ``symbol`` trades on, compared case-folded and
    whatever the option's ``chain_symbol``. For an index symbol, those are the chains the
    index's record lists, read with one ``indexes/`` request. For any other symbol, it is the
    instrument's ``tradable_chain_id``, read with one ``instruments/`` request, the chain a
    contract leg's lookup searches. Either read is sent only when the spread has a leg by id.
    An option without a ``chain_id`` refuses the leg. A stock instrument without a tradable
    chain raises ``NoTradableChainError`` for ``symbol`` before any leg is compared, as a
    contract leg's lookup does.

    Args:
        state: The client's state.
        symbol: The spread's symbol, trimmed and upper-cased.
        legs: The checked legs, in order; only those named by id are checked.
        options: The option found for each leg, in leg order.

    Raises:
        ValueError: A leg's option is not on a chain of the spread's underlying; the first
            such leg is named.
        NoTradableChainError: A stock symbol's instrument has no tradable chain, after the
            instrument read.
        UnknownSymbolError: Robinhood has no instrument for a stock ``symbol``.
        UnexpectedResponseError: The instrument read's answer has no ``results`` list, more
            than one instrument, or a result that isn't an object.
        UnreadableFieldError: The instrument can't be read.
        RequestFailedError: The read failed otherwise.
    """
    id_legs = [
        (leg.index, found.option)
        for leg, found in zip(legs, options, strict=True)
        if isinstance(leg.target, IdTarget)
    ]
    if not id_legs:
        return
    if not is_index_symbol(symbol):
        instrument = yield from instrument_for_symbol(state, symbol)
        tradable = instrument.tradable_chain_id
        if tradable is None:
            raise NoTradableChainError(symbol)
        for index, option in id_legs:
            if option.chain_id is None or option.chain_id.lower() != tradable.lower():
                msg = (
                    f"spread[{index}] names an option of {option.chain_symbol!r}, "
                    f"which is not on {symbol!r}'s tradable chain"
                )
                raise ValueError(msg)
        return
    listed = {chain_id.lower() for chain_id in (yield from index_chain_ids(state, symbol))}
    for index, option in id_legs:
        if option.chain_id is None or option.chain_id.lower() not in listed:
            msg = (
                f"spread[{index}] names an option of {option.chain_symbol!r}, "
                f"which is not on a chain {symbol!r} lists"
            )
            raise ValueError(msg)
