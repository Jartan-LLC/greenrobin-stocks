"""The order-id rule every order area shares: one pattern, its check and its predicate.

Tax lots, stock orders, option orders, app crypto and the official Crypto Trading API check a
caller's order id with :func:`check_order_id` before it goes into a request's path. The stock,
app-crypto and Crypto Trading API cancel-alls judge an open order's id with
:func:`is_order_id`, which raises nothing. The option cancel-all doesn't: it puts the id of
each open order into the cancel's path unchecked, relying on the option order model reading
an id only as a hyphenated UUID, so loosening that model's id rule would reach the path.
"""

import re

# The characters an order id may hold, which keep it one path segment; the order ids Robinhood
# has been seen to send are UUIDs, which fit. Anything else could end the id's path segment
# ("/", "?", "#"), be resolved by httpx2 ("." and ".."), be read as a separator by a server (a
# backslash, or "%2f" decoded) or make httpx2 raise its own InvalidURL, which isn't a
# ValueError (whitespace and control characters).
_ORDER_ID = re.compile(r"[A-Za-z0-9-]+")


def is_order_id(value: str) -> bool:
    """Tell whether ``value`` is one or more ASCII letters, digits or ``-``.

    Args:
        value: The id to judge.

    Returns:
        ``True`` when ``value`` can name one order in a URL path, as given.

    >>> is_order_id("0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b"), is_order_id("a/b")
    (True, False)
    """
    return _ORDER_ID.fullmatch(value) is not None


def check_order_id(value: object) -> str:
    """Check an order id before it goes into a request's path.

    The id must be one or more ASCII letters, digits or ``-``, which keeps it one path
    segment. Neither message holds the value.

    Args:
        value: The caller's order id.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty or holds a character other than an ASCII letter, a
            digit or ``-``.

    >>> check_order_id("0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b")
    '0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b'
    >>> check_order_id("%2e%2e")
    Traceback (most recent call last):
    ...
    ValueError: order_id must be one or more ASCII letters, digits or '-'
    """
    if not isinstance(value, str):
        msg = "order_id must be a string"
        raise TypeError(msg)
    if not is_order_id(value):
        msg = "order_id must be one or more ASCII letters, digits or '-'"
        raise ValueError(msg)
    return value
