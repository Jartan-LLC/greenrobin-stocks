"""A spread's argument checks: the leg keys, each leg's checks and the checked spread.

Every function here is pure and raises before any request, so a refusal sends nothing.
:func:`spread_order` checks one spread call's arguments in ``order_option_spread``'s
signature order and returns a :class:`SpreadSpec`; every later stage reads the spec, never the
raw arguments. Building a spec directly runs no check.

A leg names its option either by ``option_id`` or by its contract (``expiration_date``,
``strike``, ``option_type``), never both, and always gives ``effect``, ``action`` and
``ratio_quantity``. Every refusal of a leg names it by its position, ``spread[i]``. A leg's
contract is checked when the leg is (:func:`check_leg`), with the caller date rule for its
``expiration_date``; its ``option_id`` is held as given until :func:`spread_order`'s last check,
which checks every leg's id, in leg order, after ``time_in_force``. Nothing later checks either
again.

>>> leg = {"option_id": "58ed3651-0ef6-5622-97ba-9152a88f9150", "effect": "open",
...        "action": "buy", "ratio_quantity": 1}
>>> check_leg(0, leg, "AAPL").ratio_quantity
1
>>> check_leg(1, {**leg, "optionType": "call"}, "AAPL")
Traceback (most recent call last):
    ...
ValueError: spread[1] has the key 'optionType', renamed 'option_type' in 4.0.0
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Generic, TypeVar, cast

from greenrobin_stocks._accounts import check_account_number
from greenrobin_stocks._market_data import normalize_symbol
from greenrobin_stocks._option_orders._placement import (
    DIRECTIONS,
    POSITION_EFFECTS,
    SIDES,
    TIMES_IN_FORCE,
    ContractTarget,
    IdTarget,
    RawContract,
    RawOptionId,
    Side,
    TimeInForce,
    check_contract_target,
    check_option_id,
    check_price,
    check_whole_quantity,
)
from greenrobin_stocks._orders.choices import check_choice

LEG_KEYS: Final[tuple[str, ...]] = (
    "expiration_date",
    "strike",
    "option_type",
    "option_id",
    "effect",
    "action",
    "ratio_quantity",
)
"""The keys a leg may hold."""

RENAMED_LEG_KEYS: Final[Mapping[str, str]] = {
    "expirationDate": "expiration_date",
    "optionType": "option_type",
}
"""The leg keys 3.4.16 took that are refused, each mapped to the key that replaces it."""

CONTRACT_KEYS: Final[tuple[str, ...]] = ("expiration_date", "strike", "option_type")
"""The keys naming a leg's option by its contract."""

_EVERY_LEG_KEYS: Final = ("effect", "action", "ratio_quantity")
_MIN_LEGS: Final = 2

LegTarget = ContractTarget | IdTarget
"""A checked leg's option: by checked contract or by checked id."""

UncheckedLegTarget = ContractTarget | RawOptionId
"""A leg's option before :func:`spread_order` checks its id: an id leg's id is held as given."""

_Target = TypeVar("_Target", LegTarget, UncheckedLegTarget)


@dataclass(frozen=True, slots=True)
class SpreadLeg(Generic[_Target]):
    """One checked leg of a spread, an id leg's ``option_id`` aside.

    An id leg's ``option_id`` stays unchecked until :func:`spread_order` checks it last.

    Attributes:
        index: The leg's position in the caller's ``spread``.
        target: The leg's option, by contract or by id.
        position_effect: The leg's ``effect``, ``"open"`` or ``"close"``.
        side: The leg's ``action``.
        ratio_quantity: The leg's checked ratio quantity.
    """

    index: int
    target: _Target
    position_effect: str
    side: Side
    ratio_quantity: int


@dataclass(frozen=True, slots=True)
class SpreadSpec:
    """One spread order, every value checked by :func:`spread_order`.

    Building one directly runs no check.

    Attributes:
        symbol: The symbol, trimmed and upper-cased.
        quantity: The number of spreads.
        direction: ``"credit"`` or ``"debit"``.
        price: The net price.
        legs: The legs, in the order given.
        time_in_force: The time in force.
        account_number: The account asked for, or ``None`` for the default.
    """

    symbol: str
    quantity: Decimal
    direction: str
    price: Decimal
    legs: tuple[SpreadLeg[LegTarget], ...]
    time_in_force: TimeInForce
    account_number: str | None


def spread_order(  # noqa: PLR0913 -- one argument per order_option_spread parameter (A-1, A-4, #59)
    *,
    symbol: object,
    quantity: object,
    direction: object,
    price: object,
    spread: object,
    account_number: object,
    time_in_force: object,
) -> SpreadSpec:
    """Check one spread call's arguments in signature order and describe the spread.

    The checks run in this order, raising at the first failure: ``symbol``, ``quantity``,
    ``direction``, ``price``, ``spread`` as a whole, each leg in order, the legs naming one
    option twice, ``account_number`` when given, ``time_in_force``, then each leg's
    ``option_id``, in leg order.

    Args:
        symbol: The caller's ``symbol``.
        quantity: The caller's ``quantity``.
        direction: The caller's ``direction``, or the wrapper's.
        price: The caller's net price.
        spread: The caller's legs.
        account_number: The caller's ``account_number``.
        time_in_force: The caller's ``time_in_force``.

    Returns:
        The checked spread.

    Raises:
        TypeError: A value of a type its rule refuses.
        ValueError: A value its rule refuses, or two legs naming one option.
    """
    checked_symbol = normalize_symbol(symbol)
    checked_quantity = check_whole_quantity(quantity, "quantity", "spreads")
    checked_direction = check_choice(direction, "direction", DIRECTIONS)
    checked_price = check_price(price, "price")
    legs = tuple(
        check_leg(index, leg, checked_symbol) for index, leg in enumerate(read_legs(spread))
    )
    check_distinct_targets(legs)
    checked_number = None if account_number is None else check_account_number(account_number)
    checked_time = check_choice(time_in_force, "time_in_force", TIMES_IN_FORCE)
    return SpreadSpec(
        symbol=checked_symbol,
        quantity=checked_quantity,
        direction=checked_direction,
        price=checked_price,
        legs=tuple(_with_checked_id(leg) for leg in legs),
        time_in_force=checked_time,
        account_number=checked_number,
    )


def read_legs(spread: object) -> tuple[object, ...]:
    """Read the caller's ``spread`` once into its legs.

    Args:
        spread: The caller's ``spread``.

    Returns:
        The legs, unchecked, in order.

    Raises:
        TypeError: ``spread`` is a ``str``, ``bytes``, ``bytearray``, a mapping or not
            iterable.
        ValueError: ``spread`` has fewer than two legs.
    """
    kind = type(spread).__name__
    if isinstance(spread, str | bytes | bytearray | Mapping) or not isinstance(spread, Iterable):
        msg = f"spread must be an iterable of legs (mappings), not {kind}"
        raise TypeError(msg)
    legs = tuple(cast("Iterable[object]", spread))
    if len(legs) < _MIN_LEGS:
        msg = f"spread must have at least two legs, not {len(legs)}"
        raise ValueError(msg)
    return legs


def _with_checked_id(leg: SpreadLeg[UncheckedLegTarget]) -> SpreadLeg[LegTarget]:
    """The leg with its option id checked as ``spread[i].option_id``; a contract leg as it is."""
    target = (
        check_option_id(leg.target, f"spread[{leg.index}].option_id")
        if isinstance(leg.target, RawOptionId)
        else leg.target
    )
    return SpreadLeg(leg.index, target, leg.position_effect, leg.side, leg.ratio_quantity)


def check_leg(index: int, leg: object, symbol: str) -> SpreadLeg[UncheckedLegTarget]:
    """Check one leg: its type, its keys, its form, then its values.

    Args:
        index: The leg's position in ``spread``.
        leg: The caller's leg.
        symbol: The spread's checked symbol, which a contract leg's lookup uses.

    Returns:
        The checked leg, an id leg's ``option_id`` held as given.

    Raises:
        TypeError: The leg isn't a mapping, or a value is of a type its rule refuses.
        ValueError: A renamed or unknown key, both forms or neither, a missing key, or a
            value its rule refuses.
    """
    label = f"spread[{index}]"
    if not isinstance(leg, Mapping):
        msg = f"{label} must be a mapping of leg keys, not {type(leg).__name__}"
        raise TypeError(msg)
    keys = cast("Mapping[object, object]", leg)
    _check_keys(label, keys)
    by_id = _check_form(label, keys)
    required = (() if by_id else CONTRACT_KEYS) + _EVERY_LEG_KEYS
    for key in required:
        if key not in keys:
            msg = f"{label} is missing the key {key!r}"
            raise ValueError(msg)
    target: UncheckedLegTarget
    if by_id:
        target = RawOptionId(keys["option_id"])
    else:
        contract = RawContract(symbol, keys["expiration_date"], keys["strike"], keys["option_type"])
        target = ContractTarget(symbol, check_contract_target(contract, f"{label}."))
    effect = check_choice(keys["effect"], f"{label}.effect", POSITION_EFFECTS)
    side: Side = check_choice(keys["action"], f"{label}.action", SIDES)
    ratio = check_whole_quantity(keys["ratio_quantity"], f"{label}.ratio_quantity", "contracts")
    return SpreadLeg(index, target, effect, side, int(ratio))


def _check_keys(label: str, leg: Mapping[object, object]) -> None:
    for key in leg:
        if key in RENAMED_LEG_KEYS:
            msg = f"{label} has the key {key!r}, renamed {RENAMED_LEG_KEYS[cast('str', key)]!r} in 4.0.0"
            raise ValueError(msg)
        if key not in LEG_KEYS:
            msg = (
                f"{label} has an unknown key {key!r}; a leg takes {', '.join(map(repr, LEG_KEYS))}"
            )
            raise ValueError(msg)


def _check_form(label: str, leg: Mapping[object, object]) -> bool:
    """Say whether the leg is by id, refusing a leg that gives both forms or neither."""
    contract = [key for key in CONTRACT_KEYS if key in leg]
    if "option_id" in leg and contract:
        msg = (
            f"{label} gives option_id and {', '.join(contract)}; a leg gives either option_id "
            "or its contract (expiration_date, strike, option_type), not both"
        )
        raise ValueError(msg)
    if "option_id" not in leg and not contract:
        msg = f"{label} must give option_id or its contract (expiration_date, strike, option_type)"
        raise ValueError(msg)
    return "option_id" in leg


def check_distinct_targets(legs: Sequence[SpreadLeg[UncheckedLegTarget]]) -> None:
    """Refuse two legs whose own values name the same option, before any request.

    Two contract legs name one option when their checked expiration dates are the same day
    (``"2026-12-18"`` and ``datetime.date(2026, 12, 18)``), their strikes are equal by value
    (``122.5`` and ``122.50``) and their types the same; two id legs, when their ids give the
    same :func:`option_key`. An id that isn't a ``str`` gets no key; the id check refuses it.

    Args:
        legs: The checked legs, in order.

    Raises:
        ValueError: Two legs name the same option; the first such pair is named.
    """
    seen: dict[tuple[object, ...], int] = {}
    for leg in legs:
        key = _target_key(leg.target)
        if key is None:
            continue
        if key in seen:
            raise repeated_option(seen[key], leg.index)
        seen[key] = leg.index


def _target_key(target: UncheckedLegTarget) -> tuple[object, ...] | None:
    if isinstance(target, RawOptionId):
        option_id = target.option_id
        return ("id", option_key(option_id)) if isinstance(option_id, str) else None
    return ("contract", target.contract)


def option_key(option_id: str) -> str:
    """The form two option ids compare by: lower-cased, as an id is sent.

    Args:
        option_id: A caller's id, or a found option's ``id``.

    Returns:
        The key.
    """
    return option_id.lower()


def repeated_option(first: int, second: int) -> ValueError:
    """Make the refusal of two legs naming the same option.

    Args:
        first: The earlier leg's position.
        second: The later leg's position.

    Returns:
        The ``ValueError`` naming both legs, for the caller to raise.
    """
    return ValueError(
        f"spread[{first}] and spread[{second}] name the same option; "
        "a spread names each option once"
    )
