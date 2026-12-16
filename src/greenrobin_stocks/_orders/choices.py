"""The choice check every area shares: one exception for the type, one for the value.

``check_choice`` is the whole check, type and value. ``match_choice`` is its type rule and
matching alone, for a read that words its own refusal of a value outside its list.

>>> check_choice("buy", "side", ("buy", "sell"))
'buy'
>>> match_choice("BUY", "side", ("buy", "sell")) is None
True
"""

from collections.abc import Sequence
from typing import TypeVar

_C = TypeVar("_C", bound=str)


def check_choice(value: object, name: str, accepted: Sequence[_C]) -> _C:
    """Check that a choice is exactly one of the accepted values.

    The value is matched by its text as written: case and spacing aren't normalized, and a
    ``str`` subclass's own equality isn't used.

    Args:
        value: The caller's value.
        name: The argument's name, or the caller's label for it, shown in each message.
        accepted: The accepted values, in the order the message lists them.

    Returns:
        The member of ``accepted`` equal to ``value``, not ``value`` itself.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is a ``str`` equal to none of ``accepted``; the message lists
            them.

    >>> check_choice("BUY", "side", ("buy", "sell"))
    Traceback (most recent call last):
    ...
    ValueError: side must be one of 'buy', 'sell', not 'BUY'
    """
    member = match_choice(value, name, accepted)
    if member is not None:
        return member
    listed = ", ".join(repr(option) for option in accepted)
    msg = f"{name} must be one of {listed}, not {value!r}"
    raise ValueError(msg)


def match_choice(value: object, name: str, accepted: Sequence[_C]) -> _C | None:
    """Find the accepted value a choice is, by ``check_choice``'s type rule and matching.

    Args:
        value: The caller's value.
        name: The argument's name, or the caller's label for it, shown in the message.
        accepted: The accepted values.

    Returns:
        The member of ``accepted`` equal to ``value``, not ``value`` itself; ``None`` when
        ``value`` is a ``str`` equal to none of them.

    Raises:
        TypeError: ``value`` isn't a ``str``; the message names the type, not the value.

    >>> match_choice(5, "price_type", ("ask_price", "bid_price"))
    Traceback (most recent call last):
    ...
    TypeError: price_type must be a str, not int
    """
    if not isinstance(value, str):
        msg = f"{name} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    for member in accepted:
        # The base comparison, so a subclass's own equality can't pass a choice.
        if str.__eq__(value, member):
            return member
    return None
