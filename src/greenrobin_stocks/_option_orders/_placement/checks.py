"""Stage 1 of an option order: the choices, the per-argument checks and the checked order.

Every check is pure and raises before any request, so a refusal sends nothing. Each takes
``name``, the caller's label for the value, and shows it verbatim: ``"quantity"`` for a
single-leg order, or a spread's ``"spread[0].ratio_quantity"``. Numbers go through the
numeric-input rule first, whose ``TypeError`` and ``ValueError`` reach the caller unchanged.

:func:`single_leg_order` checks one single-leg call's arguments in signature order and
returns a :class:`SingleLegSpec` holding only checked values; every later stage reads the
spec, never the raw arguments. Building a spec directly runs no check.

>>> check_choice("open", "position_effect", POSITION_EFFECTS)
'open'
>>> check_whole_quantity("2", "quantity")
Decimal('2')
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, TypeVar

from greenrobin_stocks._accounts import check_account_number
from greenrobin_stocks._models.numeric_input import check_number, plain_decimal
from greenrobin_stocks._option_orders._placement.ticks import places

Side = Literal["buy", "sell"]
"""Which way a leg trades."""

OrderKind = Literal["limit", "stop_limit", "market"]
"""The kind of a single-leg order, which sets its ``type``, ``trigger`` and prices."""

POSITION_EFFECTS: Final[tuple[str, ...]] = ("open", "close")
"""The accepted ``position_effect`` values."""

DIRECTIONS: Final[tuple[str, ...]] = ("credit", "debit")
"""The accepted ``credit_or_debit`` and spread ``direction`` values."""

SIDES: Final[tuple[Side, ...]] = ("buy", "sell")
"""The accepted leg sides."""

OPTION_TYPES: Final[tuple[str, ...]] = ("call", "put")
"""The accepted ``option_type`` values."""

TIMES_IN_FORCE: Final[tuple[str, ...]] = ("gtc", "gfd", "ioc", "opg")
"""The accepted ``time_in_force`` values."""

_CENT_PLACES: Final = 2
_PRICES_PER_KIND: Final[dict[OrderKind, int]] = {"limit": 1, "stop_limit": 2, "market": 0}

_C = TypeVar("_C", bound=str)


def check_whole_quantity(value: object, name: str) -> Decimal:
    """Check a number of contracts: a positive whole number.

    Args:
        value: The caller's value.
        name: The caller's label for it, shown verbatim.

    Returns:
        The checked ``Decimal``, its digits kept (``"2.0"`` returns ``Decimal("2.0")``).

    Raises:
        TypeError: The numeric-input rule refuses the type.
        ValueError: The rule can't read it, or it is zero, negative or fractional.
    """
    number = check_number(value, name)
    if number <= 0 or places(number) > 0:
        msg = f"{name} must be a positive whole number of contracts, not {plain_decimal(number)}"
        raise ValueError(msg)
    return number


def check_price(value: object, name: str) -> Decimal:
    """Check an option price: positive, in whole cents.

    Args:
        value: The caller's value.
        name: The caller's label for it, shown verbatim.

    Returns:
        The checked ``Decimal``, its digits kept.

    Raises:
        TypeError: The numeric-input rule refuses the type.
        ValueError: The rule can't read it, or it is zero, negative or finer than a cent.
    """
    number = check_number(value, name)
    if number <= 0:
        msg = f"{name} must be a positive price, not {plain_decimal(number)}"
        raise ValueError(msg)
    if places(number) > _CENT_PLACES:
        msg = (
            f"{name} is {plain_decimal(number)}, "
            "but an option price is a whole number of cents ($0.01)"
        )
        raise ValueError(msg)
    return number


def check_choice(value: object, name: str, accepted: tuple[_C, ...]) -> _C:
    """Check a choice: exactly one of the accepted values.

    Args:
        value: The caller's value.
        name: The caller's label for it, shown verbatim.
        accepted: The accepted values.

    Returns:
        The member of ``accepted`` equal to ``value``.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't exactly one of ``accepted``; the message lists them.
    """
    if not isinstance(value, str):
        msg = f"{name} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    for member in accepted:
        if member == value:
            return member
    listed = ", ".join(repr(member) for member in accepted)
    msg = f"{name} must be one of {listed}, not {value!r}"
    raise ValueError(msg)


def check_direction_for_side(direction: str, side: Side, name: str) -> None:
    """Refuse a buy marked ``credit`` or a sell marked ``debit``.

    Args:
        direction: The checked ``credit_or_debit``.
        side: The leg's side.
        name: The caller's label for the direction, shown verbatim.

    Raises:
        ValueError: The direction contradicts the side.
    """
    if (side, direction) in (("buy", "credit"), ("sell", "debit")):
        msg = (
            f"{name} is {direction!r}, "
            "but a buy pays a premium ('debit') and a sell receives one ('credit')"
        )
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class ContractTarget:
    """An option named by its contract: the strike and type checked, the rest as given.

    Attributes:
        symbol: The symbol, as given; the lookup checks it.
        expiration_date: The expiration date, as given; the lookup checks it.
        strike: The checked strike.
        option_type: The checked option type, ``"call"`` or ``"put"``.
    """

    symbol: str
    expiration_date: str
    strike: Decimal
    option_type: str


@dataclass(frozen=True, slots=True)
class IdTarget:
    """An option named by its id, as given; the lookup checks it.

    Attributes:
        option_id: The option id.
    """

    option_id: str


@dataclass(frozen=True, slots=True)
class SingleLegSpec:
    """One single-leg option order, every value checked by :func:`single_leg_order`.

    Building one directly runs no check.

    Attributes:
        side: Which way the leg trades.
        kind: The order's kind.
        target: The option, by contract or by id.
        quantity: The number of contracts.
        position_effect: ``"open"`` or ``"close"``.
        direction: ``"credit"`` or ``"debit"``.
        prices: Each caller price with the argument name the caller used, in signature
            order; empty for a market order.
        time_in_force: The time in force.
        account_number: The account asked for, or ``None`` for the default.
    """

    side: Side
    kind: OrderKind
    target: ContractTarget | IdTarget
    quantity: Decimal
    position_effect: str
    direction: str
    prices: tuple[tuple[str, Decimal], ...]
    time_in_force: str
    account_number: str | None


@dataclass(frozen=True, slots=True)
class RawContract:
    """A caller's option contract, unchecked.

    Attributes:
        symbol: The caller's ``symbol``.
        expiration_date: The caller's ``expiration_date``.
        strike: The caller's ``strike``.
        option_type: The caller's ``option_type``.
    """

    symbol: str
    expiration_date: str
    strike: object
    option_type: object


@dataclass(frozen=True, slots=True, kw_only=True)
class SingleLegArgs:
    """A single-leg call's other arguments, unchecked.

    Attributes:
        quantity: The caller's ``quantity``.
        position_effect: The caller's ``position_effect``.
        credit_or_debit: The caller's ``credit_or_debit``.
        prices: Each caller price with its argument name, in signature order; ``()`` for a
            market order.
        account_number: The caller's ``account_number``.
        time_in_force: The caller's ``time_in_force``.
    """

    quantity: object
    position_effect: object
    credit_or_debit: object
    prices: tuple[tuple[str, object], ...]
    account_number: object
    time_in_force: object


def single_leg_order(
    side: Side, kind: OrderKind, target: RawContract | IdTarget, args: SingleLegArgs
) -> SingleLegSpec:
    """Check one single-leg call's arguments in signature order and describe the order.

    The checks run in this order, raising at the first failure: ``quantity``,
    ``position_effect``, ``credit_or_debit`` and its side rule, each price, ``strike`` and
    ``option_type`` (by contract), ``account_number`` when given, ``time_in_force``.
    ``symbol``, ``expiration_date`` and ``option_id`` are left to the lookup, which checks
    them before its first request.

    Args:
        side: The leg's side, from the method.
        kind: The order's kind, from the method.
        target: The caller's contract, or the option id.
        args: The caller's other arguments.

    Returns:
        The checked order.

    Raises:
        TypeError: A number of a type the numeric-input rule refuses, a choice that isn't a
            ``str``, or an ``account_number`` that isn't one.
        ValueError: A value its rule refuses, or ``prices`` not matching ``kind``.
    """
    if len(args.prices) != _PRICES_PER_KIND[kind]:
        msg = f"a {kind} order takes {_PRICES_PER_KIND[kind]} price(s), not {len(args.prices)}"
        raise ValueError(msg)
    quantity = check_whole_quantity(args.quantity, "quantity")
    position_effect = check_choice(args.position_effect, "position_effect", POSITION_EFFECTS)
    direction = check_choice(args.credit_or_debit, "credit_or_debit", DIRECTIONS)
    check_direction_for_side(direction, side, "credit_or_debit")
    prices = tuple((name, check_price(value, name)) for name, value in args.prices)
    checked = target if isinstance(target, IdTarget) else _checked_contract(target)
    account_number = None
    if args.account_number is not None:
        account_number = check_account_number(args.account_number)
    time_in_force = check_choice(args.time_in_force, "time_in_force", TIMES_IN_FORCE)
    return SingleLegSpec(
        side=side,
        kind=kind,
        target=checked,
        quantity=quantity,
        position_effect=position_effect,
        direction=direction,
        prices=prices,
        time_in_force=time_in_force,
        account_number=account_number,
    )


def _checked_contract(contract: RawContract) -> ContractTarget:
    strike = check_number(contract.strike, "strike")
    option_type = check_choice(contract.option_type, "option_type", OPTION_TYPES)
    return ContractTarget(contract.symbol, contract.expiration_date, strike, option_type)
