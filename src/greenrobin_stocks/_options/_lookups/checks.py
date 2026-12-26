"""The option lookups' input rules: expiration date, strike, option type and a required value.

Each rule raises a built-in exception naming the argument before anything is sent. The
expiration date is a calendar day, read by ``check_day``. The rules don't name the public
method called: ``led_by`` does, once, for every refusal a method's argument checks raise
inside it, so one call's refusals all read ``name(): `` then the rule's own message.
"""

import datetime
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, TypeAlias, get_args

from greenrobin_stocks._inputs.numeric_input import check_number, plain_decimal
from greenrobin_stocks._inputs.time_input import check_day

OptionType: TypeAlias = Literal["call", "put"]

_OPTION_TYPES: tuple[str, ...] = get_args(OptionType)


@dataclass(frozen=True)
class OptionFilters:
    """The contract fields a search narrows by; ``None`` where not given.

    Attributes:
        expiration_date: The expiration date.
        strike_price: The strike, as the caller's exact ``Decimal``.
        option_type: ``"call"`` or ``"put"``.
    """

    expiration_date: datetime.date | None
    strike_price: Decimal | None
    option_type: str | None


@dataclass(frozen=True)
class CheckedContract(OptionFilters):
    """The contract a one-option lookup asks for: search filters with every field set.

    Attributes:
        expiration_date: The expiration date.
        strike_price: The strike, as the caller's exact ``Decimal``.
        option_type: ``"call"`` or ``"put"``.
    """

    expiration_date: datetime.date
    strike_price: Decimal
    option_type: str


@contextmanager
def led_by(method: str) -> Generator[None, None, None]:
    """Lead each argument refusal raised inside with ``method``, as ``name(): ``.

    A ``TypeError`` or ``ValueError`` raised inside is raised again as the same object, its
    message led, so its class, notes, cause and traceback stay. Any other exception passes
    unchanged.

    Args:
        method: The public method called, such as ``"find_tradable_options"``.

    Yields:
        Nothing; the block runs the method's argument checks.

    Raises:
        TypeError: As raised inside, its message led.
        ValueError: As raised inside, its message led.

    >>> with led_by("find_tradable_options"):
    ...     check_filters(option_type="both")
    Traceback (most recent call last):
    ValueError: find_tradable_options(): option_type must be 'call' or 'put', not 'both'
    """
    try:
        yield
    except (TypeError, ValueError) as error:
        error.args = (f"{method}(): {error}",)
        raise


def refuse_none(value: object, argument: str) -> object:
    """Return ``value``, refusing ``None`` for an argument a finder requires.

    Args:
        value: The argument as given.
        argument: The argument's name.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` is ``None``; the message names ``argument``.
    """
    if value is None:
        msg = f"{argument} is required, not None"
        raise TypeError(msg)
    return value


def _strike(value: object) -> Decimal:
    strike = check_number(value, "strike_price")
    if strike <= 0:
        msg = f"strike_price must be greater than zero, not {plain_decimal(strike)}"
        raise ValueError(msg)
    return strike


def _option_type(value: object) -> str:
    if not isinstance(value, str):
        msg = f"option_type must be a str, 'call' or 'put', not {type(value).__name__}"
        raise TypeError(msg)
    normalized = value.strip().lower()
    if normalized not in _OPTION_TYPES:
        msg = f"option_type must be 'call' or 'put', not {str.__repr__(value)}"
        raise ValueError(msg)
    return normalized


def check_filters(
    *,
    expiration_date: object = None,
    strike_price: object = None,
    option_type: object = None,
) -> OptionFilters:
    """Check the search filters given, in signature order; a filter left ``None`` stays so.

    Args:
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``, or ``None``.
        strike_price: A ``Decimal``, ``str`` or integral number greater than zero, or
            ``None``.
        option_type: ``"call"`` or ``"put"`` in any case, with any surrounding space, or
            ``None``.

    Returns:
        The filters, read.

    Raises:
        TypeError: A filter of a type its rule refuses, a ``datetime`` expiration date
            or a ``float`` or ``bool`` strike included; the message names it.
        ValueError: A filter its rule can't read, or a ``strike_price`` at or below zero;
            the message names it.
    """
    return OptionFilters(
        None if expiration_date is None else check_day(expiration_date, "expiration_date"),
        None if strike_price is None else _strike(strike_price),
        None if option_type is None else _option_type(option_type),
    )


def check_contract(
    expiration_date: object, strike_price: object, option_type: object
) -> CheckedContract:
    """Check the contract fields a one-option lookup needs, in signature order.

    Args:
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
        strike_price: A ``Decimal``, ``str`` or integral number greater than zero.
        option_type: ``"call"`` or ``"put"`` in any case, with any surrounding space.

    Returns:
        The contract.

    Raises:
        TypeError: A field of a type its rule refuses, ``None`` and a ``datetime``
            expiration date included; the message names it.
        ValueError: A field its rule can't read, or a ``strike_price`` at or below zero;
            the message names it.
    """
    return CheckedContract(
        check_day(expiration_date, "expiration_date"),
        _strike(strike_price),
        _option_type(option_type),
    )
