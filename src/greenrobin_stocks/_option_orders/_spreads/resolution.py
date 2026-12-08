"""The legs' options: every leg's lookup checks before any leg's request, then the requests.

:func:`resolve_spread_legs` first checks each leg's lookup inputs, in leg order, with the
checks the option lookups run themselves: ``normalize_symbol`` and ``check_contract`` for a
leg named by its contract, ``check_instrument_id`` for a leg named by id. A refusal of any
leg's ``expiration_date``, ``strike`` or ``option_id`` raises before any leg's request, the
first refused leg's in leg order. It then runs each leg's lookup on the checked values, one
``yield from`` after another, in leg order. Each leg by id tells its lookup whether the leg opens
a position, and only an opening leg's lookup refuses an option that isn't active.
"""

from collections.abc import Sequence

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    IncompleteResponseError,
    check_instrument_id,
    normalize_symbol,
)
from greenrobin_stocks._option_orders._placement import ContractTarget, IdTarget
from greenrobin_stocks._option_orders._spreads.legs import SpreadLeg, repeated_option
from greenrobin_stocks._options import (
    CheckedContract,
    OptionInstrument,
    check_contract,
    find_contract,
    option_for_order_by_id,
)

# A leg's checked lookup: the symbol and contract to search, or the option id to read.
_CheckedTarget = tuple[str, CheckedContract] | str


def resolve_spread_legs(
    state: ClientState, legs: Sequence[SpreadLeg]
) -> Routine[list[OptionInstrument]]:
    """Find each leg's option, checking every leg's lookup before any leg's request.

    Args:
        state: The client's state.
        legs: The checked legs, in order.

    Returns:
        One found option per leg, in leg order.

    Raises:
        TypeError: A leg's lookup refuses an input's type; nothing is sent.
        ValueError: A leg's lookup refuses an input; nothing is sent.
        OptionNotFoundError: A leg's lookup raises it; every lookup error passes unchanged
            and stops the later legs' requests.
        InactiveOptionError: An opening leg's option, read by id, isn't active.
    """
    checked = [_check_target(leg.target) for leg in legs]
    found: list[OptionInstrument] = []
    for leg, target in zip(legs, checked, strict=True):
        if isinstance(target, str):
            opening = leg.position_effect != "close"
            found.append((yield from option_for_order_by_id(state, target, opening=opening)))
        else:
            found.append((yield from find_contract(state, *target)))
    return found


def _check_target(target: ContractTarget | IdTarget) -> _CheckedTarget:
    """Check a leg's lookup inputs as its lookup would, sending nothing."""
    if isinstance(target, IdTarget):
        return check_instrument_id(target.option_id, argument="option_id")
    symbol = normalize_symbol(target.symbol)
    return symbol, check_contract(target.expiration_date, target.strike, target.option_type)


def check_distinct_options(legs: Sequence[SpreadLeg], options: Sequence[OptionInstrument]) -> None:
    """Refuse two legs whose lookups found the same option.

    Args:
        legs: The checked legs, in order.
        options: The option found for each leg, in leg order.

    Raises:
        IncompleteResponseError: A found option has no ``id``.
        ValueError: Two legs found the same option; the first such pair is named.
    """
    seen: dict[str, int] = {}
    for leg, option in zip(legs, options, strict=True):
        if option.id is None:
            raise IncompleteResponseError("id")
        key = option.id.lower()
        if key in seen:
            raise repeated_option(seen[key], leg.index)
        seen[key] = leg.index


def found_option_urls(options: Sequence[OptionInstrument]) -> list[str]:
    """Read each found option's ``url``, the leg's ``option`` in the order body.

    Args:
        options: The option found for each leg, in leg order.

    Returns:
        Each option's ``url``, in leg order.

    Raises:
        IncompleteResponseError: A found option has no ``url``.
    """
    urls: list[str] = []
    for option in options:
        if option.url is None:
            raise IncompleteResponseError("url")
        urls.append(option.url)
    return urls
