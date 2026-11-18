"""The leg-underlying rule: a leg named by id must be an option of the spread's underlying."""

from collections.abc import Sequence

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._options import OptionInstrument, index_chain_ids, is_index_symbol


def check_leg_underlyings(
    state: ClientState,
    symbol: str,
    id_legs: Sequence[tuple[int, OptionInstrument]],
) -> Routine[None]:
    """Refuse a leg named by id whose option is not an option of the spread's underlying.

    A leg by id names its option without the spread's ``symbol``, so its found option is
    checked against it. For one of the index symbols SPX, NDX, VIX, RUT and XSP, the option's
    ``chain_id`` must be one of the chains the index's record lists, compared ignoring case,
    whatever its ``chain_symbol`` (an SPX spread takes an SPXW option); an option without
    ``chain_id`` is refused. That takes one ``indexes/`` read, sent only when the spread has a
    leg by id, and the record read's errors reach the caller unchanged. For every other
    symbol, the option's ``chain_symbol`` must equal ``symbol``, an absent one refused too,
    and no request is sent. The rule runs once per spread, after the legs' lookups and before
    the account read.

    Args:
        state: The client's state.
        symbol: The spread's symbol, trimmed and upper-cased.
        id_legs: Each leg named by id, as its position with its found option, in leg order;
            empty when no leg is by id.

    Raises:
        ValueError: A leg's option is of another underlying; the first such leg is named.
    """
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
