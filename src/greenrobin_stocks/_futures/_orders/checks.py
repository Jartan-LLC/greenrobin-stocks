"""The product-neutral checks the futures orders run before sending (LD-5).

Neither existing order-id check fits a futures cancel: the reads' identifier check refuses
``,`` but lets ``.`` and ``..`` through, and the crypto and stock checks don't trim, so an
id blank once trimmed passes them. Nothing here sends a request.
"""

# An order id never holds these; each would change the URL the id goes into.
_REFUSED = ("/", "?", "#")
# Path segments that would make the URL name the order list, or a path above it.
_DOT_SEGMENTS = (".", "..")


def check_order_identifier(order_id: object) -> str:
    """Return an order id trimmed, as it goes into a URL path.

    Example:
        >>> check_order_identifier("  f0f0f0f0-0000-4000-8000-0000000000d1 ")
        'f0f0f0f0-0000-4000-8000-0000000000d1'
        >>> check_order_identifier("..")
        Traceback (most recent call last):
        ...
        ValueError: order_id must not be . or ..

    Args:
        order_id: The caller's ``order_id``.

    Returns:
        ``order_id`` without its surrounding whitespace.

    Raises:
        TypeError: ``order_id`` isn't a ``str``.
        ValueError: ``order_id`` is empty once trimmed, holds ``/``, ``?`` or ``#``, or is
            ``.`` or ``..``. No message holds the value.
    """
    if not isinstance(order_id, str):
        msg = f"order_id must be a str, not {type(order_id).__name__}"
        raise TypeError(msg)
    trimmed = order_id.strip()
    if not trimmed:
        msg = "order_id is empty after trimming"
        raise ValueError(msg)
    if any(character in trimmed for character in _REFUSED):
        msg = f"order_id must not hold any of {' '.join(_REFUSED)}"
        raise ValueError(msg)
    if trimmed in _DOT_SEGMENTS:
        msg = "order_id must not be . or .."
        raise ValueError(msg)
    return trimmed
