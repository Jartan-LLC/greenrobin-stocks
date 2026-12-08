"""An option order's argument checks: the choices, each argument's check and the checked order.

Every check is pure and raises before any request, so a refusal sends nothing. Each takes
``name``, the caller's label for the value, and shows it verbatim: ``"quantity"`` for a
single-leg order, or a spread's ``"spread[0].ratio_quantity"``. Numbers go through the
numeric-input rule first, whose ``TypeError`` and ``ValueError`` reach the caller unchanged.
No check bounds a quantity or price below that rule's 100 digits: the library has no
source for Robinhood's size limits, so an order too large is left to Robinhood to refuse.

:func:`single_leg_order` checks that one single-leg call's prices match its kind, then its
arguments in signature order, and returns a :class:`SingleLegSpec` holding only checked
values; every later stage reads the spec, never the raw arguments. Building a spec directly
runs no check.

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
from greenrobin_stocks._models.time_input import check_day, day_text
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
# Per kind: whether a limit price and a stop price are given, and the refusal's words.
_PRICES_PER_KIND: Final[dict[OrderKind, tuple[tuple[bool, bool], str]]] = {
    "limit": ((True, False), "a limit price and no stop price"),
    "stop_limit": ((True, True), "a limit price and a stop price"),
    "market": ((False, False), "no price"),
}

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
    """An option named by its contract: the date, strike and type checked, the symbol as given.

    Attributes:
        symbol: The symbol, as given; the lookup checks it.
        expiration_date: The checked expiration date, written ``YYYY-MM-DD``.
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

    The id is checked before the order's first request by the lookup's own rule: a
    single-leg order's lookup is that request, and a spread checks every leg's id before
    any leg's. A check here would only repeat it.

    Attributes:
        option_id: The option id, of whatever type the caller gave.
    """

    option_id: object


@dataclass(frozen=True, slots=True)
class CallerPrice:
    """A checked caller price with the argument name the caller used, which a tick refusal shows.

    Attributes:
        name: The argument name: ``"price"``, ``"limit_price"`` or ``"stop_price"``.
        value: The checked price.
    """

    name: str
    value: Decimal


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
        limit_price: The limit price, sent as ``price``; ``None`` for a market order.
        stop_price: The stop price; ``None`` unless the order is a stop-limit order.
        time_in_force: The time in force.
        account_number: The account asked for, or ``None`` for the default.
    """

    side: Side
    kind: OrderKind
    target: ContractTarget | IdTarget
    quantity: Decimal
    position_effect: str
    direction: str
    limit_price: CallerPrice | None
    stop_price: CallerPrice | None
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
    expiration_date: object
    strike: object
    option_type: object


@dataclass(frozen=True, slots=True, kw_only=True)
class SingleLegArgs:
    """A single-leg call's other arguments, unchecked.

    Attributes:
        quantity: The caller's ``quantity``.
        position_effect: The caller's ``position_effect``.
        credit_or_debit: The caller's ``credit_or_debit``.
        limit_price: The caller's limit price with its argument name, ``price`` or
            ``limit_price``; ``None`` for a market order.
        stop_price: The caller's ``stop_price`` with its name; ``None`` unless the order is a
            stop-limit order.
        account_number: The caller's ``account_number``.
        time_in_force: The caller's ``time_in_force``.
    """

    quantity: object
    position_effect: object
    credit_or_debit: object
    limit_price: tuple[str, object] | None = None
    stop_price: tuple[str, object] | None = None
    account_number: object
    time_in_force: object


def single_leg_order(
    side: Side, kind: OrderKind, target: RawContract | IdTarget, args: SingleLegArgs
) -> SingleLegSpec:
    """Check one single-leg call's prices against ``kind``, then its arguments, and describe it.

    The checks run in this order, raising at the first failure: the prices given against
    ``kind``, ``quantity``, ``position_effect``, ``credit_or_debit`` and its side rule, each
    price, ``expiration_date``, ``strike`` and ``option_type`` (by contract), ``account_number``
    when given, ``time_in_force``, and that a market order's ``time_in_force`` isn't ``"gtc"``.
    ``symbol`` and ``option_id`` are left to the lookup, which checks them before its first
    request.

    Args:
        side: The leg's side, from the method.
        kind: The order's kind, from the method.
        target: The caller's contract, or the option id.
        args: The caller's other arguments.

    Returns:
        The checked order.

    Raises:
        TypeError: A number of a type the numeric-input rule refuses, a choice that isn't a
            ``str``, an ``account_number`` that isn't one, or an ``expiration_date`` that is a
            ``datetime`` or neither a ``datetime.date`` nor a ``str``.
        ValueError: A value its rule refuses, prices not matching ``kind``, or ``"gtc"`` on a
            market order.
    """
    expected, prices = _PRICES_PER_KIND[kind]
    if (args.limit_price is not None, args.stop_price is not None) != expected:
        msg = f"a {kind} order takes {prices}"
        raise ValueError(msg)
    quantity = check_whole_quantity(args.quantity, "quantity")
    position_effect = check_choice(args.position_effect, "position_effect", POSITION_EFFECTS)
    direction = check_choice(args.credit_or_debit, "credit_or_debit", DIRECTIONS)
    check_direction_for_side(direction, side, "credit_or_debit")
    limit_price = _checked_price(args.limit_price)
    stop_price = _checked_price(args.stop_price)
    checked = target if isinstance(target, IdTarget) else check_contract_target(target)
    account_number = None
    if args.account_number is not None:
        account_number = check_account_number(args.account_number)
    time_in_force = check_choice(args.time_in_force, "time_in_force", TIMES_IN_FORCE)
    if kind == "market" and time_in_force == "gtc":
        msg = (
            "time_in_force 'gtc' is refused for a market order, which takes 'gfd', 'ioc' or 'opg': "
            'pass time_in_force="gfd"'
        )
        raise ValueError(msg)
    return SingleLegSpec(
        side=side,
        kind=kind,
        target=checked,
        quantity=quantity,
        position_effect=position_effect,
        direction=direction,
        limit_price=limit_price,
        stop_price=stop_price,
        time_in_force=time_in_force,
        account_number=account_number,
    )


def _checked_price(price: tuple[str, object] | None) -> CallerPrice | None:
    if price is None:
        return None
    name, value = price
    return CallerPrice(name, check_price(value, name))


def check_contract_target(contract: RawContract, prefix: str = "") -> ContractTarget:
    """Check a contract's ``expiration_date``, ``strike`` and ``option_type``, in that order.

    Args:
        contract: The caller's contract; its symbol is kept as given.
        prefix: Put before each argument name in a refusal, such as ``"spread[0]."``.

    Returns:
        The contract to look up, its date written ``YYYY-MM-DD``.

    Raises:
        TypeError: A value of a type its rule refuses: an ``expiration_date`` that is a
            ``datetime`` or neither a ``datetime.date`` nor a ``str``, a ``strike`` the
            numeric-input rule refuses, or an ``option_type`` that isn't a ``str``.
        ValueError: A value its rule refuses.
    """
    day = check_day(contract.expiration_date, f"{prefix}expiration_date")
    strike = check_number(contract.strike, f"{prefix}strike")
    option_type = check_choice(contract.option_type, f"{prefix}option_type", OPTION_TYPES)
    return ContractTarget(contract.symbol, day_text(day), strike, option_type)
