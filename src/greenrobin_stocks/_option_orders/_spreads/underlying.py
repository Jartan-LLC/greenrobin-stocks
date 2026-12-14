"""The leg-underlying rule: a leg named by id must be an option of the spread's underlying."""

from collections.abc import Sequence

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._placement import IdTarget
from greenrobin_stocks._option_orders._spreads.legs import LegTarget, SpreadLeg
from greenrobin_stocks._options import FoundOption, index_chain_ids, is_index_symbol


def check_leg_underlyings(
    state: ClientState,
    symbol: str,
    legs: Sequence[SpreadLeg[LegTarget]],
    options: Sequence[FoundOption],
) -> Routine[None]:
    """Refuse a leg named by id whose option is not an option of the spread's underlying.

    A leg by id names its option without the spread's ``symbol``, so its found option is
    checked against it. For an index symbol, the option's ``chain_id`` must be one of the
    chains the index's record lists, whatever its ``chain_symbol``; that costs one ``indexes/``
    read, sent only when the spread has a leg by id. For any other symbol, the option's
    ``chain_symbol`` must equal ``symbol``. An option missing the compared field is refused.

    Args:
        state: The client's state.
        symbol: The spread's symbol, trimmed and upper-cased.
        legs: The checked legs, in order; only those named by id are checked.
        options: The option found for each leg, in leg order.

    Raises:
        ValueError: A leg's option is of another underlying; the first such leg is named.
    """
    id_legs = [
        (leg.index, found.option)
        for leg, found in zip(legs, options, strict=True)
        if isinstance(leg.target, IdTarget)
    ]
    if not id_legs:
        return
    if not is_index_symbol(symbol):
        for index, option in id_legs:
            if option.chain_symbol != symbol:
                msg = (
                    f"spread[{index}] names an option of {option.chain_symbol!r}, "
                    f"not of the spread's symbol {symbol!r}"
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
