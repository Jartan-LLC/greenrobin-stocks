"""The order-id rule every order area shares: one pattern, its check and its predicate.

Tax lots, stock orders, option orders, app crypto, the official Crypto Trading API and the futures
cancel check a caller's order id with :func:`check_order_id` before it goes into a request's path.
Every cancel-all judges an open order's id with :func:`is_order_id`, which raises nothing, in the
shared run's ``_orders.cancel_all.sort_open_orders``, so no area's model decides what reaches a
cancel's path.

The stock, option and app crypto order methods and the bank deposit and withdrawal resolve the
``ref_id`` their POST carries with :func:`check_ref_id`, before their first request.
"""

import re
import uuid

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
    segment. The ``ValueError``'s message shows the value.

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
    ValueError: order_id must be one or more ASCII letters, digits or '-', not '%2e%2e'
    """
    if not isinstance(value, str):
        msg = f"order_id must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    if not is_order_id(value):
        # The base class's own method, so a subclass can't change the message or raise.
        msg = (
            f"order_id must be one or more ASCII letters, digits or '-', not {str.__repr__(value)}"
        )
        raise ValueError(msg)
    return value


def check_ref_id(value: object) -> str:
    """Resolve the ``ref_id`` an order's or a bank transfer's POST carries.

    The caller's id must be a UUID written as ``str(uuid.uuid4())`` writes one: lower case,
    with hyphens, nothing around it. ``None`` draws a fresh UUID4. The ``ValueError``'s message
    shows the value.

    Args:
        value: The caller's ``ref_id``, or ``None``.

    Returns:
        ``value``, unchanged, or a fresh UUID4 for ``None``.

    Raises:
        TypeError: ``value`` is neither ``None`` nor a ``str``.
        ValueError: ``value`` is empty or isn't a UUID in lower case with hyphens, such as one
            in upper case, without hyphens, in braces or with a ``urn:uuid:`` prefix.

    >>> check_ref_id("1b4e28ba-2fa1-41d2-883f-0016d3cca427")
    '1b4e28ba-2fa1-41d2-883f-0016d3cca427'
    >>> check_ref_id("1B4E28BA-2FA1-41D2-883F-0016D3CCA427")  # doctest: +NORMALIZE_WHITESPACE
    Traceback (most recent call last):
    ...
    ValueError: ref_id must be a UUID in lower case with hyphens, as str(uuid.uuid4()) writes it,
    not '1B4E28BA-2FA1-41D2-883F-0016D3CCA427'
    """
    if value is None:
        return str(uuid.uuid4())
    if not isinstance(value, str):
        msg = f"ref_id must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)
    try:
        canonical = str(uuid.UUID(value)) == value
    except ValueError:
        canonical = False
    if not canonical:
        # str.__repr__, as in check_order_id.
        msg = (
            "ref_id must be a UUID in lower case with hyphens, as str(uuid.uuid4()) writes it, "
            f"not {str.__repr__(value)}"
        )
        raise ValueError(msg)
    return value
