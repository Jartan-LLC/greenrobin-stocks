"""The argument checks the official API's reads and orders share, so each refuses alike.

Package-private: in no ``__all__``.
"""

from collections.abc import Sequence
from decimal import Decimal

from greenrobin_stocks._models.numeric_input import check_number, plain_decimal
from greenrobin_stocks._orders.choices import check_choice

choice = check_choice
"""The choice check every order area shares, under the name the reads and orders call."""


def joined(values: Sequence[str]) -> str:
    """Return ``values`` quoted and joined as ``'a', 'b' or 'c'``, for a message."""
    quoted = [repr(value) for value in values]
    return f"{', '.join(quoted[:-1])} or {quoted[-1]}"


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
