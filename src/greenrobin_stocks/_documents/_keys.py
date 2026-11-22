"""Reading the fields a read filters or matches on, before it builds the records it keeps.

A read that keeps some records of a list decides on these fields alone and builds only
the records it keeps, so a record it leaves out can't stop it with a value it never uses.
"""

from typing import TypeVar

from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import JSONValue

_M = TypeVar("_M", bound=Model)


def read_keys(model: type[_M], item: JSONValue, *keys: str) -> _M:
    """Read only ``keys`` of ``item`` into a ``model``, by those fields' own rules.

    The other fields read ``None``. A key's value the field can't read raises what building
    ``item`` raises for it, so a record is never left out for a value that can't be read.

    Args:
        model: The model the list's records are read into.
        item: One record, as parsed from JSON.
        *keys: The fields to read.

    Returns:
        A model holding only ``keys``.

    Raises:
        UnreadableFieldError: ``item`` isn't an object, or a key's value can't be read.
    """
    if not isinstance(item, dict):
        return build(model, item)
    return build(model, {key: item.get(key) for key in keys})
