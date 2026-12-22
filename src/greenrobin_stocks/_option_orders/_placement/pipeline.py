"""The effectful stages of an option order, one definition each for single legs and spreads.

Both pipelines, ``place_single_leg`` here and the spreads' ``place_spread``, call the same
steps: :func:`find_option` finds an order's or leg's option and applies the opening rule
(:func:`check_opening`) to an opening one, and :func:`place_order` reads the account, writes
the body and sends it. The tick steps are ``ticks``': ``check_tick`` on a single leg's found
option, ``check_multileg_tick`` on a spread's chains. A single-leg placement sends, in this order,
the lookup's reads, the account read and one POST, and nothing else. An opening order on an
option that isn't active and tradable, or a price off the found option's tick, stops it after
the lookup, with no account read and no POST. Any exception raised after the POST may follow an
order Robinhood accepted; the order methods' docstrings and ``_request.entries``'
``PLACED_OUTCOME`` say what a caller does then.

The body carries the ``ref_id`` the method resolved with ``check_ref_id`` before any request; no
stage draws another. The send step posts with ``post_with_ref_id``, so a failure of the POST that
``noting_outcome`` notes carries ``PLACED_OUTCOME`` naming that ``ref_id`` as its note, and holds
it as ``ref_id``. It reads the reply with history's ``order_of_reply``, which raises a reply that
holds no order with an id as ``UnexpectedResponseError``, a ``RequestFailedError``, ending its
message with the same outcome and holding the same ``ref_id``, so that advice applies to it too.
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import Literal

from greenrobin_stocks._accounts import resolve_account
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._history import (
    OPTION_ORDERS_URL,
    OptionOrder,
    order_of_reply,
)
from greenrobin_stocks._option_orders._placement.bodies import OrderLeg, build_order_body
from greenrobin_stocks._option_orders._placement.checks import (
    ORDER_KINDS,
    ContractTarget,
    IdTarget,
    SingleLegSpec,
)
from greenrobin_stocks._option_orders._placement.ticks import check_tick
from greenrobin_stocks._options import (
    FoundOption,
    InactiveOptionError,
    find_contract,
    is_active,
    option_for_order_by_id,
)
from greenrobin_stocks._request import IncompleteResponseError, JSONValue
from greenrobin_stocks._request.entries import PLACED_OUTCOME, post_with_ref_id


def find_option(
    state: ClientState, target: ContractTarget | IdTarget, *, opening: bool
) -> Routine[FoundOption]:
    """Find the option an order or leg names, with one option lookup, then the opening rule.

    The target's values are checked already, so the lookup checks none of them again.

    Args:
        state: The client's state.
        target: The option, by contract or by id.
        opening: Whether the order or leg opens a position; an opening one gets
            :func:`check_opening` right after its lookup.

    Returns:
        The found option the lookup returns, with its ``id`` and ``url``.

    Raises:
        OptionNotFoundError: The lookup raises it; every lookup error passes unchanged.
        IncompleteResponseError: As :func:`check_opening`, when opening.
        InactiveOptionError: As :func:`check_opening`, when opening.
        ValueError: As :func:`check_opening`, when opening.
    """
    if isinstance(target, IdTarget):
        found = yield from option_for_order_by_id(state, target.option_id)
    else:
        found = yield from find_contract(state, target.symbol, target.contract)
    if opening:
        check_opening(target, found)
    return found


def check_opening(target: ContractTarget | IdTarget, found: FoundOption) -> None:
    """Refuse an opening order or leg on an option not active and tradable: the opening rule.

    A close skips it, for Robinhood to decide. An option found by contract always passes the
    ``state`` half, since the contract search keeps only active options. The ``tradability`` must
    be exactly ``"tradable"``, the one word recorded on an option; no other word is matched. The
    refusal names the option by the id sent for it, or, found by contract, by the found option's
    ``id``.

    Args:
        target: The option, as the order or leg names it.
        found: The option its lookup found.

    Raises:
        IncompleteResponseError: The option has no ``state``, or no ``tradability``.
        InactiveOptionError: The option's ``state`` isn't ``"active"``.
        ValueError: The option is active and its ``tradability`` isn't ``"tradable"``.
    """
    subject = target.option_id if isinstance(target, IdTarget) else found.id
    option = found.option
    if option.state is None:
        raise IncompleteResponseError("state", subject=subject)
    if not is_active(option):
        raise InactiveOptionError(subject, option.state)
    if option.tradability is None:
        raise IncompleteResponseError("tradability", subject=subject)
    if option.tradability != "tradable":
        msg = (
            f"option {subject!r} has tradability {option.tradability!r}, not 'tradable'; "
            "an opening order on it is refused"
        )
        raise ValueError(msg)


def place_order(  # noqa: PLR0913 -- the account asked for, then one argument per order body field
    state: ClientState,
    account_number: str | None,
    *,
    direction: str,
    time_in_force: str,
    legs: Sequence[OrderLeg],
    order_type: Literal["limit", "market"],
    trigger: Literal["immediate", "stop"],
    quantity: Decimal,
    price: Decimal | None,
    stop_price: Decimal | None = None,
    ref_id: str,
) -> Routine[OptionOrder]:
    """Read the account, write the body and send it: the last step of every option order.

    Args:
        state: The client's state.
        account_number: The checked account asked for, or ``None`` for the default; its number
            is sent in the query only when one was asked for.
        direction: ``"credit"`` or ``"debit"``.
        time_in_force: The checked time in force.
        legs: The legs, each with its found option's ``url``, in the order they are sent.
        order_type: ``"limit"`` or ``"market"``.
        trigger: ``"immediate"``, or ``"stop"`` for a stop-limit order.
        quantity: The checked number of contracts or spreads.
        price: The limit or net price; ``None`` for a market order.
        stop_price: The stop price of a stop-limit order.
        ref_id: The order's ``ref_id``, already checked, which the body carries.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        ValueError: ``account_number`` isn't one of the listed accounts, or matches two of them
            only when letter case is ignored; no order is sent.
        DefaultAccountError: Without an account number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        UnexpectedResponseError: A page of the account listing isn't a page of results, or links
            off Robinhood's hosts; no order is sent. After the POST, the reply holds no order with
            an id, and the order may have been placed; it holds ``ref_id`` as its ``ref_id``.
        UnreadableFieldError: The account read can't be read; no order is sent.
        RequestFailedError: A request failed. A failure of the POST that ``noting_outcome``
            notes holds ``ref_id`` as its ``ref_id``.
    """
    account = yield from resolve_account(state, account_number)
    body = build_order_body(
        account_url=account.url,
        direction=direction,
        time_in_force=time_in_force,
        legs=legs,
        order_type=order_type,
        trigger=trigger,
        quantity=quantity,
        price=price,
        stop_price=stop_price,
        ref_id=ref_id,
    )
    number = None if account_number is None else account.number
    return (yield from send_option_order(state, body, account_number=number, ref_id=ref_id))


def send_option_order(
    state: ClientState, body: dict[str, JSONValue], *, account_number: str | None, ref_id: str
) -> Routine[OptionOrder]:
    """POST one option order, resent only after a 401, and read Robinhood's reply.

    Args:
        state: The client's state.
        body: The order's body.
        account_number: The number of the listing entry the caller's account number
            matched, in the listing's spelling, sent as ``account_numbers`` in the query;
            ``None`` sends no query.
        ref_id: The ``ref_id`` ``body`` carries.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        UnexpectedResponseError: The success reply has no body, isn't a JSON object, holds a
            value a field can't read, or has no order id. Robinhood may have placed the
            order: its message ends with that outcome, its ``ref_id`` is ``ref_id``, and
            ``body`` holds the reply. It is a ``RequestFailedError``, as every
            ``UnexpectedResponseError`` is.
        RequestFailedError: The POST failed; only a 401 resends it. A failure that
            ``noting_outcome`` notes carries ``PLACED_OUTCOME`` naming ``ref_id`` as its note,
            and ``ref_id`` as its ``ref_id``.
    """
    params = None if account_number is None else {"account_numbers": account_number}
    return (
        yield from post_with_ref_id(
            state,
            OPTION_ORDERS_URL,
            params=params,
            json=body,
            ref_id=ref_id,
            outcome=PLACED_OUTCOME,
            reader=lambda answer, outcome: order_of_reply(
                answer, url=OPTION_ORDERS_URL, outcome=outcome
            ),
        )
    )


def place_single_leg(
    state: ClientState, spec: SingleLegSpec, *, ref_id: str
) -> Routine[OptionOrder]:
    """Place one checked single-leg order: lookup, opening rule, ticks, account, one POST.

    Args:
        state: The client's state.
        spec: The checked order.
        ref_id: The order's ``ref_id``, already checked, which its one POST carries.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        ValueError: An opening order's option isn't tradable, a price is off the found option's
            tick, or the account isn't listed, as :func:`place_order` raises it; no order is sent.
        OptionNotFoundError: No option matches the contract or has the id, as :func:`find_option`
            raises it.
        AmbiguousOptionError: Several options match the contract, as :func:`find_option` raises it.
        NoTradableChainError: The symbol has no tradable option chain, as :func:`find_option`
            raises it.
        UnknownSymbolError: Robinhood doesn't know the symbol, as :func:`find_option` raises it.
        InactiveOptionError: An opening order's option isn't active, as :func:`find_option`
            raises it.
        IncompleteResponseError: The option's record lacks a field the order needs, as
            :func:`find_option` raises it.
        DefaultAccountError: Without an account number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        UnexpectedResponseError: A read answered with something other than what was asked for,
            before the POST with no order sent, or after it, as :func:`place_order` raises it.
        UnreadableFieldError: A read before the POST can't be read; no order is sent.
        RequestFailedError: A request failed.
    """
    found = yield from find_option(state, spec.target, opening=spec.position_effect != "close")
    prices = spec.prices
    for price in (prices.limit, prices.stop):
        if price is not None:
            check_tick(price.value, price.name, found.option.min_ticks)
    rule = ORDER_KINDS[spec.kind]
    return (
        yield from place_order(
            state,
            spec.account_number,
            direction=spec.direction,
            time_in_force=spec.time_in_force,
            legs=[OrderLeg(spec.position_effect, spec.side, 1, found.url)],
            order_type=rule.order_type,
            trigger=rule.trigger,
            quantity=spec.quantity,
            price=None if prices.limit is None else prices.limit.value,
            stop_price=None if prices.stop is None else prices.stop.value,
            ref_id=ref_id,
        )
    )
