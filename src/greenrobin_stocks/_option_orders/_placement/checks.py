"""An option order's argument checks: the choices, each argument's check and the checked order.

Every check is pure and raises before any request, so a refusal sends nothing. Each takes
``name``, the caller's label for the value, and shows it verbatim: ``"quantity"`` for a
single-leg order, or a spread's ``"spread[0].ratio_quantity"``. Numbers go through the
numeric-input rule first, whose ``TypeError`` and ``ValueError`` reach the caller unchanged.
No check bounds a quantity or price below that rule's 100 digits: the library has no
source for Robinhood's size limits, so an order too large is left to Robinhood to refuse.

:func:`single_leg_order` checks that one single-leg call's prices match its kind, then its
arguments in signature order, and returns a :class:`SingleLegSpec` holding only checked
values; every later stage reads the spec, never the raw arguments, and checks none of them
again. Building a spec directly runs no check. :data:`ORDER_KINDS` is the one table of what
each kind sends and takes: its order ``type``, its ``trigger`` and the class of its prices,
whose fields are the prices it takes, so a spec's prices can't disagree with its kind.

>>> check_choice("open", "position_effect", POSITION_EFFECTS)
'open'
>>> check_whole_quantity("2", "quantity", "contracts")
Decimal('2')
"""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from decimal import Decimal
from typing import ClassVar, Final, Literal

from greenrobin_stocks._accounts import check_account_number
from greenrobin_stocks._inputs.numeric_input import check_number, plain_decimal
from greenrobin_stocks._inputs.time_input import check_day
from greenrobin_stocks._market_data import check_instrument_id, normalize_symbol
from greenrobin_stocks._options import CheckedContract
from greenrobin_stocks._orders.choices import check_choice
from greenrobin_stocks._orders.increments import places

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

TimeInForce = Literal["gtc", "gfd", "ioc", "opg"]
"""How long an option order stays open."""

TIMES_IN_FORCE: Final[tuple[TimeInForce, ...]] = ("gtc", "gfd", "ioc", "opg")
"""The accepted ``time_in_force`` values."""

_CENT_PLACES: Final = 2


def check_whole_quantity(value: object, name: str, unit: str) -> Decimal:
    """Check a count of contracts or spreads: a positive whole number.

    Args:
        value: The caller's value.
        name: The caller's label for it, shown verbatim.
        unit: What it counts, ``"contracts"`` or ``"spreads"``, named in the refusal.

    Returns:
        The checked ``Decimal``, its digits kept (``"2.0"`` returns ``Decimal("2.0")``).

    Raises:
        TypeError: The numeric-input rule refuses the type.
        ValueError: The rule can't read it, or it is zero, negative or fractional.
    """
    number = check_number(value, name)
    if number <= 0 or places(number) > 0:
        msg = f"{name} must be a positive whole number of {unit}, not {plain_decimal(number)}"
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
    """An option named by its contract, every value checked: the lookup searches with them.

    Attributes:
        symbol: The checked symbol, trimmed and upper-cased.
        contract: The checked expiration date, strike and option type.
    """

    symbol: str
    contract: CheckedContract


@dataclass(frozen=True, slots=True)
class IdTarget:
    """An option named by its checked id: the lookup reads it as it is.

    Attributes:
        option_id: The id, lower-cased: the form sent.
    """

    option_id: str


@dataclass(frozen=True, slots=True)
class RawOptionId:
    """A caller's option id, unchecked.

    Attributes:
        option_id: The id, of whatever type the caller gave.
    """

    option_id: object


def check_option_id(raw: RawOptionId) -> IdTarget:
    """Check a caller's option id: the one check an id gets on the order path.

    Args:
        raw: The caller's id.

    Returns:
        The target holding the id lower-cased.

    Raises:
        TypeError: The id isn't a ``str``; the message names ``option_id``.
        ValueError: The id isn't 8-4-4-4-12 hexadecimal digits; the message names
            ``option_id``.
    """
    return IdTarget(check_instrument_id(raw.option_id, argument="option_id"))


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
class RawPrice:
    """A caller's price, unchecked, with the argument name the caller used.

    Attributes:
        name: The argument name: ``"price"``, ``"limit_price"`` or ``"stop_price"``.
        value: The caller's value.
    """

    name: str
    value: object


@dataclass(frozen=True, slots=True)
class LimitPrices:
    """A limit order's prices: a limit price and no stop price.

    Attributes:
        limit: The limit price, sent as ``price``.
        stop: Always ``None``: a limit order has no stop price, and no field to hold one.
    """

    limit: CallerPrice
    stop: ClassVar[None] = None


@dataclass(frozen=True, slots=True)
class StopLimitPrices:
    """A stop-limit order's prices: a limit price and a stop price.

    Attributes:
        limit: The limit price, sent as ``price``.
        stop: The stop price.
    """

    limit: CallerPrice
    stop: CallerPrice


@dataclass(frozen=True, slots=True)
class MarketPrices:
    """A market order's prices: none.

    Attributes:
        limit: Always ``None``: a market order has no limit price.
        stop: Always ``None``: a market order has no stop price.
    """

    limit: ClassVar[None] = None
    stop: ClassVar[None] = None


Prices = LimitPrices | StopLimitPrices | MarketPrices
"""The prices of one single-leg order; the class is the order's kind."""


@dataclass(frozen=True, slots=True)
class KindRule:
    """What one kind of single-leg order sends and takes.

    Attributes:
        order_type: The body's ``type``.
        trigger: The body's ``trigger``.
        prices: The class of the kind's prices; its fields are the prices the kind takes.
        takes: The prices the kind takes, in words, for the refusal of others.
    """

    order_type: Literal["limit", "market"]
    trigger: Literal["immediate", "stop"]
    prices: type[Prices]
    takes: str


ORDER_KINDS: Final[Mapping[OrderKind, KindRule]] = {
    "limit": KindRule("limit", "immediate", LimitPrices, "a limit price and no stop price"),
    "stop_limit": KindRule("limit", "stop", StopLimitPrices, "a limit price and a stop price"),
    "market": KindRule("market", "immediate", MarketPrices, "no price"),
}
"""Each kind's order ``type``, ``trigger`` and prices: the one table the spec and body read."""


@dataclass(frozen=True, slots=True)
class SingleLegSpec:
    """One single-leg option order, every value checked by :func:`single_leg_order`.

    Building one directly runs no check. The order's kind is its prices' class, so no second
    field can state another.

    Attributes:
        side: Which way the leg trades.
        target: The option, by contract or by id.
        quantity: The number of contracts.
        position_effect: ``"open"`` or ``"close"``.
        direction: ``"credit"`` or ``"debit"``.
        prices: The order's prices, of its kind's class in :data:`ORDER_KINDS`.
        time_in_force: The time in force.
        account_number: The account asked for, or ``None`` for the default.
    """

    side: Side
    target: ContractTarget | IdTarget
    quantity: Decimal
    position_effect: str
    direction: str
    prices: Prices
    time_in_force: TimeInForce
    account_number: str | None

    @property
    def kind(self) -> OrderKind:
        """The order's kind: the row of :data:`ORDER_KINDS` whose class its prices are."""
        return next(kind for kind, rule in ORDER_KINDS.items() if type(self.prices) is rule.prices)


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
    limit_price: RawPrice | None = None
    stop_price: RawPrice | None = None
    account_number: object
    time_in_force: object


def single_leg_order(
    side: Side, kind: OrderKind, target: RawContract | RawOptionId, args: SingleLegArgs
) -> SingleLegSpec:
    """Check one single-leg call's prices against ``kind``, then its arguments, and describe it.

    Each check raises at the first failure. ``symbol`` or ``option_id`` is checked last, after
    ``time_in_force``.

    Args:
        side: The leg's side, from the method.
        kind: The order's kind, from the method.
        target: The caller's contract, or the option id.
        args: The caller's other arguments.

    Returns:
        The checked order.

    Raises:
        TypeError: A number of a type the numeric-input rule refuses, a choice that isn't a
            ``str``, an ``account_number`` that isn't one, an ``expiration_date`` that is a
            ``datetime`` or neither a ``datetime.date`` nor a ``str``, or a ``symbol`` or
            ``option_id`` that isn't a ``str``.
        ValueError: A value its rule refuses, prices not matching ``kind``, or ``"gtc"`` on a
            market order.
    """
    rule = ORDER_KINDS[kind]
    taken = tuple(field.name for field in fields(rule.prices))
    given = {
        name: price
        for name, price in (("limit", args.limit_price), ("stop", args.stop_price))
        if price is not None
    }
    if given.keys() != set(taken):
        msg = f"a {kind} order takes {rule.takes}"
        raise ValueError(msg)
    quantity = check_whole_quantity(args.quantity, "quantity", "contracts")
    position_effect = check_choice(args.position_effect, "position_effect", POSITION_EFFECTS)
    direction = check_choice(args.credit_or_debit, "credit_or_debit", DIRECTIONS)
    check_direction_for_side(direction, side, "credit_or_debit")
    prices = rule.prices(**{name: _checked_price(given[name]) for name in taken})
    pending = (
        target
        if isinstance(target, RawOptionId)
        else (target.symbol, check_contract_target(target))
    )
    account_number = (
        None if args.account_number is None else check_account_number(args.account_number)
    )
    time_in_force = check_choice(args.time_in_force, "time_in_force", TIMES_IN_FORCE)
    if kind == "market" and time_in_force == "gtc":
        msg = (
            "time_in_force 'gtc' is refused for a market order, which takes 'gfd', 'ioc' or 'opg': "
            'pass time_in_force="gfd"'
        )
        raise ValueError(msg)
    return SingleLegSpec(
        side=side,
        target=_checked_target(pending),
        quantity=quantity,
        position_effect=position_effect,
        direction=direction,
        prices=prices,
        time_in_force=time_in_force,
        account_number=account_number,
    )


def _checked_price(price: RawPrice) -> CallerPrice:
    return CallerPrice(price.name, check_price(price.value, price.name))


def _checked_target(
    pending: RawOptionId | tuple[str, CheckedContract],
) -> ContractTarget | IdTarget:
    """Check the id, or the symbol of a contract whose other values are checked."""
    if isinstance(pending, RawOptionId):
        return check_option_id(pending)
    symbol, contract = pending
    return ContractTarget(normalize_symbol(symbol), contract)


def check_contract_target(contract: RawContract, prefix: str = "") -> CheckedContract:
    """Check a contract's ``expiration_date``, ``strike`` and ``option_type``, in that order.

    Args:
        contract: The caller's contract; its symbol is left to the caller to check.
        prefix: Put before each argument name in a refusal, such as ``"spread[0]."``.

    Returns:
        The checked contract, which the lookup searches with as it is.

    Raises:
        TypeError: A value of a type its rule refuses: an ``expiration_date`` that is a
            ``datetime`` or neither a ``datetime.date`` nor a ``str``, a ``strike`` the
            numeric-input rule refuses, or an ``option_type`` that isn't a ``str``.
        ValueError: A value its rule refuses.
    """
    day = check_day(contract.expiration_date, f"{prefix}expiration_date")
    strike = check_number(contract.strike, f"{prefix}strike")
    option_type = check_choice(contract.option_type, f"{prefix}option_type", OPTION_TYPES)
    return CheckedContract(day, strike, option_type)
