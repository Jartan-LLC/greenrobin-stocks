"""The markets' argument rules, checked before anything is sent.

Each refusal names the argument; a refused ``market`` or ``direction`` also shows the value as
passed, and a refused ``direction`` the values accepted. A ``date`` is a calendar day, checked by ``check_day`` in
:mod:`greenrobin_stocks._inputs.time_input`.
"""

import re

_MARKET = re.compile("[A-Za-z0-9]+")
_DIRECTIONS = ("up", "down")


def _require_str(value: object, argument: str) -> str:
    if not isinstance(value, str):
        msg = f"{argument} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    return value


def normalized_mic(mic: str) -> str:
    """Put a MIC in the form sent and matched, for the caller's value and the listed ones alike.

    Args:
        mic: A market's MIC, as the caller or Robinhood wrote it.

    Returns:
        ``mic`` trimmed and upper-cased.

    >>> normalized_mic(" xnys ")
    'XNYS'
    """
    return mic.strip().upper()


def checked_market(value: object) -> str:
    """Check a market's MIC; it goes into a URL path, so only letters and digits pass.

    Args:
        value: The caller's ``market``.

    Returns:
        The MIC trimmed and upper-cased, the form sent and matched.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty after trimming, or holds anything but ASCII letters
            and digits.
    """
    given = _require_str(value, "market")
    market = given.strip()
    if not market:
        msg = "market must not be empty or blank"
        raise ValueError(msg)
    if not _MARKET.fullmatch(market):
        msg = f"market must hold only ASCII letters and digits, not {str.__repr__(given)}"
        raise ValueError(msg)
    return normalized_mic(market)


def checked_direction(value: object) -> str:
    """Check a movers direction.

    Args:
        value: The caller's ``direction``.

    Returns:
        ``"up"`` or ``"down"``: the direction trimmed and lower-cased, the form sent.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't ``up`` or ``down`` after trimming, in any case.
    """
    direction = _require_str(value, "direction")
    normalized = direction.strip().lower()
    if normalized not in _DIRECTIONS:
        msg = f"direction must be 'up' or 'down', not {direction!r}"
        raise ValueError(msg)
    return normalized
