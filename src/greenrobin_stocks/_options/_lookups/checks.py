"""The option lookups' input rules: expiration date, strike and option type.

Each rule raises a built-in exception naming the argument before anything is sent.
"""

import datetime
import re
from dataclasses import dataclass
from decimal import Decimal

from greenrobin_stocks._models.numeric_input import check_number

_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", re.ASCII)
_OPTION_TYPES = ("call", "put")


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


def read_date(value: object, *, argument: str) -> datetime.date:
    """Read a ``YYYY-MM-DD`` date naming a real calendar day.

    The whole string must be the date, in ASCII digits, with no surrounding space.

    Args:
        value: The value to read.
        argument: The argument's or field's name, for the error messages.

    Returns:
        The date.

    Raises:
        TypeError: ``value`` isn't a ``str``, a ``datetime.date`` included.
        ValueError: ``value`` isn't in ``YYYY-MM-DD`` form, or names no real day.
    """
    if not isinstance(value, str):
        msg = f"{argument} must be a str in YYYY-MM-DD form, not {type(value).__name__}"
        raise TypeError(msg)
    found = _DATE.fullmatch(value)
    if found is None:
        msg = f"{argument} must be in YYYY-MM-DD form"
        raise ValueError(msg)
    date = _real_day(*(int(part) for part in found.groups()))
    if date is None:
        # Raised outside the except block, so the constructor's error isn't its context.
        msg = f"{argument} must name a real calendar day"
        raise ValueError(msg)
    return date


def _real_day(year: int, month: int, day: int) -> datetime.date | None:
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


def _option_type(value: object) -> str:
    if not isinstance(value, str):
        msg = f"option_type must be a str, 'call' or 'put', not {type(value).__name__}"
        raise TypeError(msg)
    normalized = value.strip().lower()
    if normalized not in _OPTION_TYPES:
        msg = "option_type must be 'call' or 'put'"
        raise ValueError(msg)
    return normalized


def check_filters(
    *, expiration_date: object = None, strike_price: object = None, option_type: object = None
) -> OptionFilters:
    """Check the search filters given, in signature order; a filter left ``None`` stays so.

    Args:
        expiration_date: A ``YYYY-MM-DD`` string, or ``None``.
        strike_price: A ``Decimal``, ``str`` or integral number, or ``None``.
        option_type: ``"call"`` or ``"put"`` in any case, with any surrounding space, or
            ``None``.

    Returns:
        The filters, read.

    Raises:
        TypeError: A filter of a type its rule refuses, a ``float`` or ``bool`` strike
            included; the message names it.
        ValueError: A filter its rule can't read; the message names it.
    """
    return OptionFilters(
        None if expiration_date is None else read_date(expiration_date, argument="expiration_date"),
        None if strike_price is None else check_number(strike_price, "strike_price"),
        None if option_type is None else _option_type(option_type),
    )


def check_contract(
    expiration_date: object, strike_price: object, option_type: object
) -> CheckedContract:
    """Check the three contract fields a one-option lookup needs, in signature order.

    Args:
        expiration_date: A ``YYYY-MM-DD`` string.
        strike_price: A ``Decimal``, ``str`` or integral number.
        option_type: ``"call"`` or ``"put"`` in any case, with any surrounding space.

    Returns:
        The contract.

    Raises:
        TypeError: A field of a type its rule refuses, ``None`` included; the message
            names it.
        ValueError: A field its rule can't read; the message names it.
    """
    return CheckedContract(
        read_date(expiration_date, argument="expiration_date"),
        check_number(strike_price, "strike_price"),
        _option_type(option_type),
    )
