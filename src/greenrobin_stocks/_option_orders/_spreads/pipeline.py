"""Spread placement: the legs' options, the checks they allow, the account, then one POST.

A spread sends, in this order, each leg's lookup requests in leg order, for a spread with a
leg by id one read of the chains its symbol trades on (``indexes/`` for an index, the
``instruments/`` record for any other symbol), the reads of the chains the legs sit on (for an
index its ``indexes/`` record and one ``options/chains/`` read per listed chain, for any other
symbol its ``instruments/`` record and ``options/chains/<id>/``), the account read and one POST,
and nothing else. A net price off a used chain's multi-leg tick stops it after the chain reads,
before the account read. The find step with its opening rule, the tick step, and the
account, body and send step, are placement's: the single leg calls the same find and send
definitions. No exception is caught here: any raised after the POST, an unreadable reply
included, may follow an order Robinhood accepted, and the spread methods' docstrings say what a
caller does then.
"""

from collections.abc import Sequence

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._history import OptionOrder
from greenrobin_stocks._option_orders._placement import (
    OrderLeg,
    check_multileg_tick,
    place_order,
)
from greenrobin_stocks._option_orders._spreads.legs import SpreadSpec
from greenrobin_stocks._option_orders._spreads.resolution import (
    check_distinct_options,
    resolve_spread_legs,
)
from greenrobin_stocks._option_orders._spreads.underlying import check_leg_underlyings
from greenrobin_stocks._options import (
    FoundOption,
    OptionTickSchedule,
    chain_for_symbol,
    is_index_symbol,
)
from greenrobin_stocks._options._lookups.chains import resolve_chains


def place_spread(state: ClientState, spec: SpreadSpec, *, ref_id: str) -> Routine[OptionOrder]:
    """Place one checked spread: the legs' lookups, their checks, the account, one POST.

    Args:
        state: The client's state.
        spec: The checked spread.
        ref_id: The order's ``ref_id``, already checked, which its one POST carries.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        ValueError: An opening leg's option isn't tradable, two legs found the same option, or a
            leg by id is not on a chain of the spread's symbol (on an index spread, a chain the
            index lists; otherwise the instrument's ``tradable_chain_id``, when it has one), with
            no account read and no POST; or the net price is off the ``min_ticks_multileg`` tick
            of a chain the legs sit on, after the chain reads, with no account read and no POST;
            or the account isn't listed, as :func:`place_order` raises it.
        OptionNotFoundError: No option matches a leg's contract or has its id, as
            :func:`find_option` raises it.
        AmbiguousOptionError: Several options match a leg's contract, as :func:`find_option`
            raises it.
        NoTradableChainError: The symbol has no tradable option chain, as :func:`find_option`
            raises it for a contract leg, or, with a leg by id on a stock spread, the instrument
            read finds none; no account read and no POST follow.
        UnknownSymbolError: Robinhood doesn't know the symbol, as :func:`find_option` raises it
            for a contract leg, or, with a leg by id on a stock spread, has no instrument for
            ``symbol``; no account read and no POST follow.
        InactiveOptionError: An opening leg's option isn't active, as :func:`find_option` raises
            it.
        IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
            option has no ``state`` or ``tradability``, as :func:`find_option` raises it; or a
            chain read finds a chain without ``id``, or an index's listed chain without
            ``symbol``, as :func:`chain_for_symbol` and :func:`resolve_chains` raise them.
        DefaultAccountError: Without an account number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        UnexpectedResponseError: A read answered with something other than what was asked for,
            before the POST with no order sent, or after it, as :func:`place_order` raises it.
        UnreadableFieldError: A read before the POST can't be read; no order is sent.
        RequestFailedError: A request failed. The instrument read's failures, an answer without
            one instrument included, are raised before any account read.
    """
    options = yield from resolve_spread_legs(state, spec.legs)
    check_distinct_options(spec.legs, options)
    yield from check_leg_underlyings(state, spec.symbol, spec.legs, options)
    schedules = yield from _multileg_schedules(state, spec.symbol, options)
    check_multileg_tick(spec.price, schedules)
    return (
        yield from place_order(
            state,
            spec.account_number,
            direction=spec.direction,
            time_in_force=spec.time_in_force,
            legs=[
                OrderLeg(leg.position_effect, leg.side, leg.ratio_quantity, found.url)
                for leg, found in zip(spec.legs, options, strict=True)
            ],
            order_type="limit",
            trigger="immediate",
            quantity=spec.quantity,
            price=spec.price,
            ref_id=ref_id,
        )
    )


def _multileg_schedules(
    state: ClientState, symbol: str, options: Sequence[FoundOption]
) -> Routine[list[OptionTickSchedule | None]]:
    """Read the ``min_ticks_multileg`` of each chain the legs' options sit on.

    The chains are the options' ``chain_id``s, compared case-folded. For an index, every chain
    it lists is read, and only those are kept; for any other symbol, its tradable chain.
    """
    used = {found.option.chain_id.lower() for found in options if found.option.chain_id}
    if is_index_symbol(symbol):
        refs = yield from resolve_chains(state, symbol)
        return [
            ref.record.min_ticks_multileg
            for ref in refs
            if ref.record is not None and ref.id.lower() in used
        ]
    chain = yield from chain_for_symbol(state, symbol)
    return [chain.min_ticks_multileg] if chain.id.lower() in used else []
