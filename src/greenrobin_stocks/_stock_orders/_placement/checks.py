"""Stage 1 of stock placement: the caller's arguments checked into one ``OrderSpec``.

Each check is pure and raises the built-in ``TypeError`` or ``ValueError`` before any request,
naming the argument (or the caller's label for it) and, where it helps, the value and the
values accepted; no message carries an account number. :func:`check_order` is the one place
that runs them, in one fixed order, so a call with several mistakes is refused for the first:

0. the named kind: a price argument the named kind doesn't send;
1. the symbol;
2. each number, in signature order, as the numeric-input rule reads it, then greater than
   zero;
3. each choice, in signature order: ``side``, ``trail_type``, ``time_in_force``,
   ``market_hours``;
4. the session rule: the library sends only limit orders outside regular hours;
5. the whole-share rule on the quantity, by order kind and session, then its places against
   ``QUANTITY_PLACES``;
6. each caller price's band places, every failing price named together; the by-dollar $1
   minimum, then the amount's whole cents;
7. the market time-in-force rule: a market order refuses ``"gtc"``.

Each builder (:func:`quantity_order`, :func:`dollar_order`, :func:`trailing_order`, and the
tax-lot sell's ``tax_lot_sale``) states its inputs to those steps in an :class:`Asked` and
builds its kind's spec from what :func:`check_order` returns. The tick rule needs the
instrument record, so it runs after that read (:func:`check_ticks`).
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import ClassVar, Final, Generic, Literal, TypeVar, cast

from greenrobin_stocks._inputs.numeric_input import check_number, plain_decimal
from greenrobin_stocks._market_data import normalize_symbol
from greenrobin_stocks._orders.choices import check_choice
from greenrobin_stocks._orders.increments import places
from greenrobin_stocks._stock_orders._placement.increments import (
    AMOUNT_PLACES,
    BELOW_ONE_PLACES,
    QUANTITY_PLACES,
    band_places,
    on_band,
    on_tick,
)

Side = Literal["buy", "sell"]
TimeInForce = Literal["gtc", "gfd"]
Session = Literal["regular_hours", "extended_hours", "all_day_hours"]
TrailType = Literal["amount", "percentage"]
OrderKind = Literal["market", "limit", "stop_loss", "stop_limit", "trailing_stop"]
NamedKind = Literal["market", "limit", "stop_loss", "stop_limit"]

SIDES: Final[tuple[Side, ...]] = ("buy", "sell")
TIMES_IN_FORCE: Final[tuple[TimeInForce, ...]] = ("gtc", "gfd")
SESSIONS: Final[tuple[Session, ...]] = ("regular_hours", "extended_hours", "all_day_hours")
TRAIL_TYPES: Final[tuple[TrailType, ...]] = ("amount", "percentage")

_KIND_WORDS: Final[dict[OrderKind, str]] = {
    "market": "market",
    "limit": "limit",
    "stop_loss": "stop-loss",
    "stop_limit": "stop-limit",
    "trailing_stop": "trailing-stop",
}
# The caller prices each kind sends; a trailing stop's prices are computed, not the caller's.
_SENT_PRICES: Final[dict[OrderKind, frozenset[str]]] = {
    "market": frozenset(),
    "limit": frozenset({"limit_price"}),
    "stop_loss": frozenset({"stop_price"}),
    "stop_limit": frozenset({"limit_price", "stop_price"}),
    "trailing_stop": frozenset(),
}
_OUTSIDE_REGULAR_HOURS: Final = "orders outside regular hours take whole shares"
# Not None: a trailing caller's None trail type is checked, and refused, like any other value.
_NO_TRAIL_TYPE: Final = object()

_V = TypeVar("_V")


@dataclass(frozen=True, slots=True, kw_only=True)
class MarketSpec:
    """A market order by share quantity, its caller values checked.

    Constructing one runs no check: its maker has run them (the builders below, or a tax-lot
    sell building the spec for its lots' total). The same holds for every spec type here.

    Attributes:
        kind: ``"market"``, on the class.
        symbol: The symbol, trimmed and upper-cased.
        side: The order's side.
        quantity: The share quantity.
        time_in_force: How long the order stays open.
        market_hours: The session the order trades in.
    """

    kind: ClassVar[Literal["market"]] = "market"
    symbol: str
    side: Side
    quantity: Decimal
    time_in_force: TimeInForce
    market_hours: Session


@dataclass(frozen=True, slots=True, kw_only=True)
class DollarSpec:
    """A market order by dollar amount, its caller values checked.

    Attributes:
        kind: ``"market"``, on the class.
        symbol: The symbol, trimmed and upper-cased.
        side: The order's side.
        amount_in_dollars: The amount.
        time_in_force: How long the order stays open.
        market_hours: The session the order trades in.
    """

    kind: ClassVar[Literal["market"]] = "market"
    symbol: str
    side: Side
    amount_in_dollars: Decimal
    time_in_force: TimeInForce
    market_hours: Session


@dataclass(frozen=True, slots=True, kw_only=True)
class LimitSpec:
    """A limit order, its caller values checked.

    Attributes:
        kind: ``"limit"``, on the class.
        symbol: The symbol, trimmed and upper-cased.
        side: The order's side.
        quantity: The share quantity.
        limit_price: The caller's limit price.
        time_in_force: How long the order stays open.
        market_hours: The session the order trades in.
    """

    kind: ClassVar[Literal["limit"]] = "limit"
    symbol: str
    side: Side
    quantity: Decimal
    limit_price: Decimal
    time_in_force: TimeInForce
    market_hours: Session


@dataclass(frozen=True, slots=True, kw_only=True)
class StopLossSpec:
    """A stop-loss order, its caller values checked.

    Attributes:
        kind: ``"stop_loss"``, on the class.
        symbol: The symbol, trimmed and upper-cased.
        side: The order's side.
        quantity: The share quantity.
        stop_price: The caller's stop price.
        time_in_force: How long the order stays open.
        market_hours: The session the order trades in.
    """

    kind: ClassVar[Literal["stop_loss"]] = "stop_loss"
    symbol: str
    side: Side
    quantity: Decimal
    stop_price: Decimal
    time_in_force: TimeInForce
    market_hours: Session


@dataclass(frozen=True, slots=True, kw_only=True)
class StopLimitSpec:
    """A stop-limit order, its caller values checked.

    Attributes:
        kind: ``"stop_limit"``, on the class.
        symbol: The symbol, trimmed and upper-cased.
        side: The order's side.
        quantity: The share quantity.
        limit_price: The caller's limit price.
        stop_price: The caller's stop price.
        time_in_force: How long the order stays open.
        market_hours: The session the order trades in.
    """

    kind: ClassVar[Literal["stop_limit"]] = "stop_limit"
    symbol: str
    side: Side
    quantity: Decimal
    limit_price: Decimal
    stop_price: Decimal
    time_in_force: TimeInForce
    market_hours: Session


@dataclass(frozen=True, slots=True, kw_only=True)
class TrailingSpec:
    """A trailing-stop order, its caller values checked.

    Attributes:
        kind: ``"trailing_stop"``, on the class.
        symbol: The symbol, trimmed and upper-cased.
        side: The order's side.
        quantity: The share quantity.
        trail_amount: The trail, as written.
        trail_type: How ``trail_amount`` reads.
        time_in_force: How long the order stays open.
        market_hours: The session the order trades in.
    """

    kind: ClassVar[Literal["trailing_stop"]] = "trailing_stop"
    symbol: str
    side: Side
    quantity: Decimal
    trail_amount: Decimal
    trail_type: TrailType
    time_in_force: TimeInForce
    market_hours: Session


QuantitySpec = MarketSpec | LimitSpec | StopLossSpec | StopLimitSpec
OrderSpec = MarketSpec | DollarSpec | LimitSpec | StopLossSpec | StopLimitSpec | TrailingSpec


@dataclass(frozen=True, slots=True, kw_only=True)
class Numbers(Generic[_V]):
    """What a builder's number step checked, for the later steps and for its spec.

    Attributes:
        kind: The order kind the numbers describe.
        quantities: Each share quantity step 5 checks, by the caller's label for it.
        prices: The caller prices step 6 and the tick check read: ``limit_price`` then
            ``stop_price``, those given.
        amount_in_dollars: A by-dollar order's amount, which step 6 checks; ``None``
            otherwise.
        values: The checked numbers the builder's spec takes, as the builder holds them.
    """

    kind: OrderKind
    quantities: tuple[tuple[str, Decimal], ...] = ()
    prices: dict[str, Decimal] = field(default_factory=dict[str, Decimal])
    amount_in_dollars: Decimal | None = None
    values: _V


@dataclass(frozen=True, slots=True, kw_only=True)
class Asked(Generic[_V]):
    """One builder's inputs to :func:`check_order`, as the caller passed them.

    Attributes:
        symbol: The caller's symbol.
        numbers: The builder's number step: checks its numbers in signature order and
            returns them.
        side: The caller's side (or the side the builder fixes).
        time_in_force: The caller's time in force.
        market_hours: The caller's session.
        trail_type: The caller's trail type, left unset by a builder that takes none.
        named_kind: The kind the caller's method places, or ``None`` when the prices choose.
        prices: Each price argument as given, by name, for the named-kind step.
    """

    symbol: object
    numbers: Callable[[], Numbers[_V]]
    side: object
    time_in_force: object
    market_hours: object
    trail_type: object = _NO_TRAIL_TYPE
    named_kind: OrderKind | None = None
    prices: Mapping[str, object] = field(default_factory=dict[str, object])


@dataclass(frozen=True, slots=True, kw_only=True)
class Checked(Generic[_V]):
    """The checked values of one order, which its builder makes its spec from.

    Attributes:
        symbol: The symbol, trimmed and upper-cased.
        numbers: What the number step checked.
        side: The order's side.
        trail_type: How a trail reads, or ``None`` for a builder that takes no trail type.
        time_in_force: How long the order stays open.
        market_hours: The session the order trades in.
    """

    symbol: str
    numbers: Numbers[_V]
    side: Side
    trail_type: TrailType | None
    time_in_force: TimeInForce
    market_hours: Session


def check_order(asked: Asked[_V]) -> Checked[_V]:
    """Run every stage-1 check on one order's arguments, in the module's order.

    Args:
        asked: The builder's inputs.

    Returns:
        The checked values.

    Raises:
        TypeError: A price the named kind doesn't send is given, the symbol or a number is
            of a refused type, or a choice isn't a ``str``.
        ValueError: Any other refusal, the first in the module's order.
    """
    if asked.named_kind is not None:
        _check_named_kind(asked.named_kind, asked.prices)
    symbol = normalize_symbol(asked.symbol)
    numbers = asked.numbers()
    side: Side = check_choice(asked.side, "side", SIDES)
    trail_type: TrailType | None = (
        None
        if asked.trail_type is _NO_TRAIL_TYPE
        else check_choice(asked.trail_type, "trail_type", TRAIL_TYPES)
    )
    time_in_force: TimeInForce = check_choice(asked.time_in_force, "time_in_force", TIMES_IN_FORCE)
    market_hours: Session = check_choice(asked.market_hours, "market_hours", SESSIONS)
    check_session(market_hours, kind=numbers.kind)
    for label, quantity in numbers.quantities:
        check_quantity(quantity, label, kind=numbers.kind, market_hours=market_hours)
    check_prices(numbers.prices)
    if numbers.amount_in_dollars is not None:
        check_dollar_minimum(numbers.amount_in_dollars)
        check_dollar_cents(numbers.amount_in_dollars)
    check_market_time_in_force(time_in_force, kind=numbers.kind, side=side)
    return Checked(
        symbol=symbol,
        numbers=numbers,
        side=side,
        trail_type=trail_type,
        time_in_force=time_in_force,
        market_hours=market_hours,
    )


def _check_named_kind(kind: OrderKind, prices: Mapping[str, object]) -> None:
    for name, value in prices.items():
        if value is not None and name not in _SENT_PRICES[kind]:
            msg = f"a {_KIND_WORDS[kind]} order takes no {name}"
            raise TypeError(msg)


def check_positive(value: object, name: str) -> Decimal:
    """Check a caller number and that it is greater than zero.

    Args:
        value: The number the caller passed.
        name: The argument's name, shown in every message.

    Returns:
        The exact ``Decimal`` of ``value``, its digits kept.

    Raises:
        TypeError: The numeric-input rule refuses the type.
        ValueError: ``value`` isn't a finite number, or isn't greater than zero.
    """
    number = check_number(value, name)
    if not number > 0:
        msg = f"{name} must be greater than zero, not {plain_decimal(number)}"
        raise ValueError(msg)
    return number


def check_quantity(value: Decimal, name: str, *, kind: OrderKind, market_hours: Session) -> None:
    """Check a share quantity against the whole-share rule and the quantity-places rule.

    Only a market order in regular hours takes a fractional quantity; a whole value written
    with decimals (``10.000``) is whole.

    Args:
        value: A quantity :func:`check_positive` returned.
        name: The caller's label for it, shown verbatim (``"quantity"``, or a lot's).
        kind: The order kind.
        market_hours: The order's session.

    Raises:
        ValueError: ``value`` is fractional on another kind or session, or has more than
            ``QUANTITY_PLACES`` decimal places.
    """
    shown = plain_decimal(value)
    if places(value) and (kind != "market" or market_hours != "regular_hours"):
        reasons: list[str] = []
        if kind != "market":
            reasons.append(f"a {_KIND_WORDS[kind]} order takes whole shares")
        if market_hours != "regular_hours":
            reasons.append(_OUTSIDE_REGULAR_HOURS)
        msg = f"{name} must be a whole number of shares, not {shown}: {', and '.join(reasons)}"
        raise ValueError(msg)
    if places(value) > QUANTITY_PLACES:
        msg = f"{name} is {shown}, but a quantity takes at most {QUANTITY_PLACES} decimal places"
        raise ValueError(msg)


def check_prices(prices: Mapping[str, Decimal]) -> None:
    """Check each caller price's decimal places against its band.

    Args:
        prices: Each price by the argument name it came in, in the order to report them.

    Raises:
        ValueError: A price has more places than its band takes; the message names every
            such price.
    """
    failures: list[str] = []
    for name, price in prices.items():
        if not on_band(price):
            allowed = band_places(price)
            band = "below $1" if allowed == BELOW_ONE_PLACES else "from $1 up"
            failures.append(
                f"{name} is {plain_decimal(price)}, but prices {band} take at most {allowed} "
                "decimal places"
            )
    if failures:
        raise ValueError("; ".join(failures))


def check_ticks(prices: Mapping[str, Decimal], tick: Decimal) -> None:
    """Check each caller price is a whole multiple of the instrument's tick.

    Args:
        prices: Each price by the argument name it came in, in the order to report them.
        tick: The instrument's ``min_tick_size``.

    Raises:
        ValueError: A price isn't a multiple of ``tick``; the message names every such
            price and the tick. Also raised when a price is given and ``tick`` isn't greater
            than zero, which only a bug in greenrobin-stocks causes.
    """
    shown_tick = plain_decimal(tick)
    failures = [
        f"{name} is {plain_decimal(price)}, not a multiple of the instrument's tick {shown_tick}"
        for name, price in prices.items()
        if not on_tick(price, tick)
    ]
    if failures:
        raise ValueError("; ".join(failures))


def check_dollar_minimum(amount: Decimal) -> None:
    """Check a by-dollar amount is at least $1, Robinhood's fractional minimum.

    Args:
        amount: An amount :func:`check_positive` returned.

    Raises:
        ValueError: ``amount`` is under $1.
    """
    if amount < 1:
        msg = f"amount_in_dollars must be at least $1, not {plain_decimal(amount)}"
        raise ValueError(msg)


def check_dollar_cents(amount: Decimal) -> None:
    """Check a by-dollar amount is in whole cents.

    The amount is sent as written and never rounded, so one with more places is refused.
    Places are counted on the value, so ``1.500`` has 1.

    Args:
        amount: An amount :func:`check_positive` returned.

    Raises:
        ValueError: ``amount`` has more than ``AMOUNT_PLACES`` decimal places.
    """
    if places(amount) > AMOUNT_PLACES:
        msg = (
            f"amount_in_dollars is {plain_decimal(amount)}, but a dollar amount takes at most "
            f"{AMOUNT_PLACES} decimal places"
        )
        raise ValueError(msg)


def check_market_time_in_force(time_in_force: TimeInForce, *, kind: OrderKind, side: Side) -> None:
    """Refuse ``"gtc"`` on a market order, buy or sell, which takes ``"gfd"``.

    Args:
        time_in_force: The checked time in force.
        kind: The order kind.
        side: The order side, named in the message.

    Raises:
        ValueError: A market order has ``time_in_force`` ``"gtc"``.
    """
    if kind == "market" and time_in_force == "gtc":
        msg = (
            f"time_in_force 'gtc' is refused for a market {side}, which takes 'gfd': "
            'pass time_in_force="gfd"'
        )
        raise ValueError(msg)


def check_session(market_hours: Session, *, kind: OrderKind) -> None:
    """Refuse a session other than regular hours on any kind but a limit order.

    Args:
        market_hours: The checked session.
        kind: The order kind.

    Raises:
        ValueError: ``market_hours`` isn't ``"regular_hours"`` and ``kind`` isn't
            ``"limit"``.
    """
    if market_hours != "regular_hours" and kind != "limit":
        msg = (
            f"market_hours is {market_hours!r}, but this library sends only limit orders outside "
            "regular hours"
        )
        raise ValueError(msg)


def caller_prices(spec: OrderSpec) -> dict[str, Decimal]:
    """List a spec's caller prices by argument name.

    Args:
        spec: The order.

    Returns:
        ``limit_price`` then ``stop_price``, those its kind sends.
    """
    match spec:
        case LimitSpec():
            return {"limit_price": spec.limit_price}
        case StopLossSpec():
            return {"stop_price": spec.stop_price}
        case StopLimitSpec():
            return {"limit_price": spec.limit_price, "stop_price": spec.stop_price}
        case MarketSpec() | DollarSpec() | TrailingSpec():
            return {}


def quantity_order(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
    symbol: object,
    quantity: object,
    side: object,
    *,
    limit_price: object = None,
    stop_price: object = None,
    time_in_force: object,
    market_hours: object,
    named_kind: NamedKind | None = None,
) -> QuantitySpec:
    """Check a share-quantity order: market, limit, stop-loss or stop-limit.

    Without ``named_kind``, the kind follows from the prices given: both, stop-limit; the
    limit only, limit; the stop only, stop-loss; neither, market; and a price left as ``None``
    is not checked. With ``named_kind``, the kind is the named one: each price that kind sends
    is required, so a ``None`` for it raises ``TypeError`` instead of turning the order into
    another kind, and a price it doesn't send raises ``TypeError`` before any other check.

    Args:
        symbol: The caller's symbol.
        quantity: The share quantity.
        side: ``"buy"`` or ``"sell"``.
        limit_price: The limit price, or ``None``.
        stop_price: The stop price, or ``None``.
        time_in_force: ``"gtc"`` or ``"gfd"``.
        market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.
        named_kind: The kind a named order method places, or ``None`` for the generic
            ``order``.

    Returns:
        The checked order.

    Raises:
        TypeError: The symbol or a number is of a refused type, a price ``named_kind``
            sends is ``None``, a price it doesn't send is given, or a choice isn't a ``str``.
        ValueError: Any other refusal, the first in the module's order.
    """

    def numbers() -> Numbers[tuple[Decimal, Decimal | None, Decimal | None]]:
        checked_quantity = check_positive(quantity, "quantity")
        limit = _price(limit_price, "limit_price", required=named_kind in {"limit", "stop_limit"})
        stop = _price(stop_price, "stop_price", required=named_kind in {"stop_loss", "stop_limit"})
        prices = {"limit_price": limit, "stop_price": stop}
        return Numbers(
            kind=_kind_by_prices(limit, stop),
            quantities=(("quantity", checked_quantity),),
            prices={name: price for name, price in prices.items() if price is not None},
            values=(checked_quantity, limit, stop),
        )

    checked = check_order(
        Asked(
            symbol=symbol,
            numbers=numbers,
            side=side,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind=named_kind,
            prices={"limit_price": limit_price, "stop_price": stop_price},
        )
    )
    checked_quantity, limit, stop = checked.numbers.values
    if limit is not None and stop is not None:
        return StopLimitSpec(
            symbol=checked.symbol,
            side=checked.side,
            quantity=checked_quantity,
            limit_price=limit,
            stop_price=stop,
            time_in_force=checked.time_in_force,
            market_hours=checked.market_hours,
        )
    if limit is not None:
        return LimitSpec(
            symbol=checked.symbol,
            side=checked.side,
            quantity=checked_quantity,
            limit_price=limit,
            time_in_force=checked.time_in_force,
            market_hours=checked.market_hours,
        )
    if stop is not None:
        return StopLossSpec(
            symbol=checked.symbol,
            side=checked.side,
            quantity=checked_quantity,
            stop_price=stop,
            time_in_force=checked.time_in_force,
            market_hours=checked.market_hours,
        )
    return MarketSpec(
        symbol=checked.symbol,
        side=checked.side,
        quantity=checked_quantity,
        time_in_force=checked.time_in_force,
        market_hours=checked.market_hours,
    )


def dollar_order(
    symbol: object,
    amount_in_dollars: object,
    side: object,
    *,
    time_in_force: object,
    market_hours: object,
) -> DollarSpec:
    """Check a by-dollar market order.

    Args:
        symbol: The caller's symbol.
        amount_in_dollars: The amount, at least $1, in whole cents.
        side: ``"buy"`` or ``"sell"``.
        time_in_force: ``"gtc"`` or ``"gfd"``.
        market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

    Returns:
        The checked order, kind ``"market"``.

    Raises:
        TypeError: The symbol or the amount is of a refused type, or a choice isn't a ``str``.
        ValueError: Any other refusal, the first in the module's order.
    """

    def numbers() -> Numbers[Decimal]:
        amount = check_positive(amount_in_dollars, "amount_in_dollars")
        return Numbers(kind="market", amount_in_dollars=amount, values=amount)

    checked = check_order(
        Asked(
            symbol=symbol,
            numbers=numbers,
            side=side,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="market",
        )
    )
    return DollarSpec(
        symbol=checked.symbol,
        side=checked.side,
        amount_in_dollars=checked.numbers.values,
        time_in_force=checked.time_in_force,
        market_hours=checked.market_hours,
    )


def trailing_order(  # noqa: PLR0913 -- arguments fixed by the convention (A-1, A-2, A-4)
    symbol: object,
    quantity: object,
    side: object,
    trail_amount: object,
    *,
    trail_type: object,
    time_in_force: object,
    market_hours: object,
) -> TrailingSpec:
    """Check a trailing-stop order.

    The trail is sent as written and checked only to be a positive number.

    Args:
        symbol: The caller's symbol.
        quantity: The share quantity, whole.
        side: ``"buy"`` or ``"sell"``.
        trail_amount: The trail: dollars, or a percentage of the last trade price.
        trail_type: ``"amount"`` or ``"percentage"``.
        time_in_force: ``"gtc"`` or ``"gfd"``.
        market_hours: ``"regular_hours"``, ``"extended_hours"`` or ``"all_day_hours"``.

    Returns:
        The checked order, kind ``"trailing_stop"``.

    Raises:
        TypeError: The symbol or a number is of a refused type, or a choice isn't a ``str``.
        ValueError: Any other refusal, the first in the module's order.
    """

    def numbers() -> Numbers[tuple[Decimal, Decimal]]:
        checked_quantity = check_positive(quantity, "quantity")
        checked_trail = check_positive(trail_amount, "trail_amount")
        return Numbers(
            kind="trailing_stop",
            quantities=(("quantity", checked_quantity),),
            values=(checked_quantity, checked_trail),
        )

    checked = check_order(
        Asked(
            symbol=symbol,
            numbers=numbers,
            side=side,
            trail_type=trail_type,
            time_in_force=time_in_force,
            market_hours=market_hours,
            named_kind="trailing_stop",
        )
    )
    checked_quantity, checked_trail = checked.numbers.values
    return TrailingSpec(
        symbol=checked.symbol,
        side=checked.side,
        quantity=checked_quantity,
        trail_amount=checked_trail,
        # Set: check_order checks a trail type whenever the Asked carries one, as this one does.
        trail_type=cast("TrailType", checked.trail_type),
        time_in_force=checked.time_in_force,
        market_hours=checked.market_hours,
    )


def _price(value: object, name: str, *, required: bool) -> Decimal | None:
    if value is None and not required:
        return None
    return check_positive(value, name)


def _kind_by_prices(limit_price: Decimal | None, stop_price: Decimal | None) -> OrderKind:
    if limit_price is not None:
        return "limit" if stop_price is None else "stop_limit"
    return "market" if stop_price is None else "stop_loss"
