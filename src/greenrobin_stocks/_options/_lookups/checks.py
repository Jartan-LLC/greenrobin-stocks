"""The option lookups' input rules: expiration date, strike, option type and a required value.

Each rule raises a built-in exception naming the argument before anything is sent. The
expiration date is a calendar day, read by ``check_day``. The rules take ``method``, the public
method being called: the option type's ``TypeError`` and a required value's lead with it, as
``name(): ``; with ``None``, as on the option-order path, the message is the argument's alone.
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, TypeAlias, get_args

from greenrobin_stocks._inputs.numeric_input import check_number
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


def _led(method: str | None, message: str) -> str:
    """``message``, led by ``method()`` when a method is given."""
    return message if method is None else f"{method}(): {message}"


def refuse_none(value: object, argument: str, *, method: str | None) -> object:
    """Return ``value``, refusing ``None`` for an argument a finder requires.

    Args:
        value: The argument as given.
        argument: The argument's name.
        method: The public method called, or ``None``.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` is ``None``; the message names ``argument``, led by
            ``method`` when one is given.
    """
    if value is None:
        raise TypeError(_led(method, f"{argument} is required, not None"))
    return value


def _option_type(value: object, method: str | None) -> str:
    if not isinstance(value, str):
        msg = f"option_type must be a str, 'call' or 'put', not {type(value).__name__}"
        raise TypeError(_led(method, msg))
    normalized = value.strip().lower()
    if normalized not in _OPTION_TYPES:
        msg = "option_type must be 'call' or 'put'"
        raise ValueError(msg)
    return normalized


def check_filters(
    *,
    expiration_date: object = None,
    strike_price: object = None,
    option_type: object = None,
    method: str | None,
) -> OptionFilters:
    """Check the search filters given, in signature order; a filter left ``None`` stays so.

    Args:
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``, or ``None``.
        strike_price: A ``Decimal``, ``str`` or integral number, or ``None``.
        option_type: ``"call"`` or ``"put"`` in any case, with any surrounding space, or
            ``None``.
        method: The public method called, named in the option type's ``TypeError``; or
            ``None``.

    Returns:
        The filters, read.

    Raises:
        TypeError: A filter of a type its rule refuses, a ``datetime`` expiration date
            or a ``float`` or ``bool`` strike included; the message names it.
        ValueError: A filter its rule can't read; the message names it.
    """
    return OptionFilters(
        None if expiration_date is None else check_day(expiration_date, "expiration_date"),
        None if strike_price is None else check_number(strike_price, "strike_price"),
        None if option_type is None else _option_type(option_type, method),
    )


def check_contract(
    expiration_date: object, strike_price: object, option_type: object, *, method: str | None
) -> CheckedContract:
    """Check the contract fields a one-option lookup needs, in signature order.

    Args:
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
        strike_price: A ``Decimal``, ``str`` or integral number.
        option_type: ``"call"`` or ``"put"`` in any case, with any surrounding space.
        method: The public method called, named in the option type's ``TypeError``; or
            ``None``.

    Returns:
        The contract.

    Raises:
        TypeError: A field of a type its rule refuses, ``None`` and a ``datetime``
            expiration date included; the message names it.
        ValueError: A field its rule can't read; the message names it.
    """
    return CheckedContract(
        check_day(expiration_date, "expiration_date"),
        check_number(strike_price, "strike_price"),
        _option_type(option_type, method),
    )
