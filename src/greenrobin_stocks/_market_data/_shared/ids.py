"""The reader of a model field that holds a list of Robinhood ids."""

import re
from typing import cast

from greenrobin_stocks._models.base import ID_REGEX

_ID_PATTERN = re.compile(ID_REGEX)


def id_list(value: object) -> list[str]:
    """Read a list of ids, each a hyphenated UUID in either case, as Robinhood sent them.

    A model declares the field with ``converted_field(id_list, "a list of hyphenated UUIDs")``,
    so a value this refuses reads as ``<Model>.<field>: expected a list of hyphenated UUIDs``.

    Args:
        value: The field's value, present.

    Returns:
        The ids as sent, in listed order.

    Raises:
        TypeError: ``value`` isn't a list, or an item isn't a ``str``.
        ValueError: An item isn't an id.
    """
    if not isinstance(value, list):
        raise TypeError
    items = cast("list[object]", value)
    for item in items:
        if not isinstance(item, str):
            raise TypeError
        if not _ID_PATTERN.fullmatch(item):
            raise ValueError
    return cast("list[str]", items)
