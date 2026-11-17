"""The leg-underlying rule: a leg named by id must be an option of the spread's symbol."""

from collections.abc import Sequence

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._options import OptionInstrument


def check_leg_underlyings(
    state: ClientState,  # noqa: ARG001 -- the routine's frozen signature; index spreads read it
    symbol: str,
    id_legs: Sequence[tuple[int, OptionInstrument]],
) -> Routine[None]:
    """Refuse a leg named by id whose option is not an option of the spread's symbol.

    A leg by id names its option without the spread's ``symbol``, so its found option's
    ``chain_symbol`` must equal ``symbol``; an absent ``chain_symbol`` is refused too. The
    rule runs once per spread, after the legs' lookups and before the account read, and
    sends no request.

    Args:
        state: The client's state.
        symbol: The spread's symbol, trimmed and upper-cased.
        id_legs: Each leg named by id, as its position with its found option, in leg order;
            empty when no leg is by id.

    Raises:
        ValueError: A leg's option is of another symbol; the first such leg is named.
    """
    yield from ()
    for index, option in id_legs:
        if option.chain_symbol != symbol:
            msg = (
                f"spread[{index}] names an option of {option.chain_symbol!r}, "
                f"not of the spread's symbol {symbol!r}"
            )
            raise ValueError(msg)
