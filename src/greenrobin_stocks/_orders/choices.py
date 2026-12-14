"""The choice check every order area shares: one exception for the type, one for the value.

>>> check_choice("buy", "side", ("buy", "sell"))
'buy'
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
    if not isinstance(value, str):
        msg = f"{name} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    for member in accepted:
        # The base comparison, so a subclass's own equality can't pass a choice.
        if str.__eq__(value, member):
            return member
    listed = ", ".join(repr(member) for member in accepted)
    msg = f"{name} must be one of {listed}, not {value!r}"
    raise ValueError(msg)
