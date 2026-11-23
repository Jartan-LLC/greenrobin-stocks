"""The argument checks the official API's reads and orders share, so each refuses alike.

Package-private: in no ``__all__``.
"""

from collections.abc import Sequence
from decimal import Decimal

from greenrobin_stocks._models.numeric_input import check_number, plain_decimal


def joined(values: Sequence[str]) -> str:
    """Return ``values`` quoted and joined as ``'a', 'b' or 'c'``, for a message."""
    quoted = [repr(value) for value in values]
    return f"{', '.join(quoted[:-1])} or {quoted[-1]}"


def choice(value: object, name: str, values: Sequence[str]) -> str:
    """Return the member of ``values`` equal to ``value``.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't one of ``values``.
    """
    if not isinstance(value, str):
        msg = f"{name} must be a str, one of {joined(values)}, not {type(value).__name__}"
        raise TypeError(msg)
    for member in values:
        # The base comparison, so a subclass's own equality can't pass a choice.
        if str.__eq__(value, member):
            return member
    one_of = "" if len(values) == 2 else "one of "  # noqa: PLR2004 -- "a or b" reads plainer
    msg = f"{name} must be {one_of}{joined(values)}, not {value!r}"
    raise ValueError(msg)


def positive(value: object, name: str) -> Decimal:
    """Return ``value`` as the exact ``Decimal`` it is, when it is greater than zero.

    Raises:
        TypeError: ``value`` is a ``bool``, a ``float`` or another type the numeric rule
            refuses.
        ValueError: ``value`` is malformed, not finite, or zero or below.
    """
    checked = check_number(value, name)
    if checked <= 0:
        msg = f"{name} must be greater than zero, not {plain_decimal(checked)}"
        raise ValueError(msg)
    return checked
