"""The comparison of an official-API order reply with what its request sent.

The placement and the cancels take a 2xx reply as the order asked about only when it agrees
with the request on every field both hold; ``differing_field`` is that one rule.
"""

import string
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation

from greenrobin_stocks._models.base import Model
from greenrobin_stocks._request import JSONValue

# A reply may write a sent value in another form (an id's or a word's letter case, a decimal's
# trailing zeros), and a field it leaves out isn't evidence of another order, so only a value
# both sides hold, and that differs as a value, counts. ASCII only: no other letter folds.
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def differing_field(reply: Model, sent: Mapping[str, JSONValue]) -> str | None:
    """Return the path of the first field sent whose value in ``reply`` differs, or ``None``.

    Each key of ``sent`` is read from ``reply`` as its attribute of that name; one that reads
    ``None`` (left out, ``null`` or ``""``, by the model's own rule) is skipped. A sent object
    is compared field by field with the nested model. Text is equal once both sides are
    lower-cased by ASCII rules; a number the model reads as a ``Decimal`` is equal to the sent
    text read as a ``Decimal``, exponent and trailing zeros ignored. Any other pair differs.

    Args:
        reply: The reply, built as its model.
        sent: The request's body.

    Returns:
        The dotted path of the first field that differs, in ``sent``'s order, such as
        ``"symbol"`` or ``"limit_order_config.limit_price"``; ``None`` when none does.
    """
    return _first_difference(reply, sent, "")


def _first_difference(reply: Model, sent: Mapping[str, JSONValue], prefix: str) -> str | None:
    """Return ``differing_field``'s answer, each path starting with ``prefix``."""
    for key, sent_value in sent.items():
        value: object = getattr(reply, key, None)
        if value is None:
            continue
        path = prefix + key
        if isinstance(sent_value, dict):
            if not isinstance(value, Model):
                return path
            nested = _first_difference(value, sent_value, f"{path}.")
            if nested is not None:
                return nested
        elif not _same_value(value, sent_value):
            return path
    return None


def _same_value(value: object, sent: JSONValue) -> bool:
    """Say whether a reply's read ``value`` is the ``sent`` text written in another form."""
    if not isinstance(sent, str):
        return False
    if isinstance(value, str):
        return value.translate(_ASCII_LOWER) == sent.translate(_ASCII_LOWER)
    if isinstance(value, Decimal):
        try:
            return value == Decimal(sent)
        except InvalidOperation:
            return False
    return False
