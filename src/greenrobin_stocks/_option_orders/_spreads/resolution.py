"""The legs' options: each leg's lookup in leg order, and the checks on the found options.

Every leg's values are checked before any request (``spread_order``), so a refused leg sends
nothing for any leg. :func:`resolve_spread_legs` runs placement's find step on each leg in leg
order, one ``yield from`` after another; an opening leg gets the opening rule right after its
lookup, so a refused leg stops the later legs' lookups.
"""

from collections.abc import Sequence

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._placement import find_option
from greenrobin_stocks._option_orders._spreads.legs import (
    LegTarget,
    SpreadLeg,
    option_key,
    repeated_option,
)
from greenrobin_stocks._options import FoundOption


def resolve_spread_legs(
    state: ClientState, legs: Sequence[SpreadLeg[LegTarget]]
) -> Routine[list[FoundOption]]:
    """Find each leg's option, in leg order, applying the opening rule to each opening leg.

    Args:
        state: The client's state.
        legs: The checked legs, in order.

    Returns:
        One found option per leg, in leg order.

    Raises:
        OptionNotFoundError: A leg's lookup raises it; every lookup error passes unchanged
            and stops the later legs' requests.
        IncompleteResponseError: An opening leg's option has no ``state`` or ``tradability``.
        InactiveOptionError: An opening leg's option, read by id, isn't active.
        ValueError: An opening leg's option isn't tradable.
    """
    found: list[FoundOption] = []
    for leg in legs:
        opening = leg.position_effect != "close"
        found.append((yield from find_option(state, leg.target, opening=opening)))
    return found


def check_distinct_options(
    legs: Sequence[SpreadLeg[LegTarget]], options: Sequence[FoundOption]
) -> None:
    """Refuse two legs whose lookups found the same option.

    Args:
        legs: The checked legs, in order.
        options: The option found for each leg, in leg order.

    Raises:
        ValueError: Two legs found the same option; the first such pair is named.
    """
    seen: dict[str, int] = {}
    for leg, option in zip(legs, options, strict=True):
        key = option_key(option.id)
        if key in seen:
            raise repeated_option(seen[key], leg.index)
        seen[key] = leg.index


def found_option_urls(options: Sequence[FoundOption]) -> list[str]:
    """Read each found option's ``url``, the leg's ``option`` in the order body.

    Args:
        options: The option found for each leg, in leg order.

    Returns:
        Each option's ``url``, in leg order.
    """
    return [option.url for option in options]
