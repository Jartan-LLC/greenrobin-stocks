"""The check on a flag a caller passes, such as ``store_session`` or ``with_dividends``.

Owned by no slot, so every flag a caller passes is refused with the same message. Standard
library only, as the rest of the package.
"""


def check_bool(parameter: str, value: object) -> bool:
    """Return ``value`` when it is a ``bool``; ``0``, ``1`` and ``"false"`` are refused.

    Raises:
        TypeError: ``value`` isn't a ``bool``.
    """
    if not isinstance(value, bool):
        msg = f"{parameter} must be a bool, not {type(value).__name__}"
        raise TypeError(msg)
    return value
