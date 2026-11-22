"""Reading the fields a read filters or matches on, before it builds the records it keeps.

A read that keeps some records of a list decides on these fields alone and builds only
the records it keeps, so a record it leaves out can't stop it with a value it never uses.
The fields come back as their values, not as a model, so what a read decided on can't
stand in for a built record.
"""

from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import JSONValue


def read_keys(model: type[Model], item: JSONValue, *keys: str) -> dict[str, str | None]:
    """Read only ``keys`` of ``item``, each by its text field's rule in ``model``.

    A key's value the field can't read raises what building ``item`` raises for it, so a
    record is never left out for a value that can't be read.

    Args:
        model: The model the list's records are read into.
        item: One record, as parsed from JSON.
        *keys: The fields to read, each a text field of ``model``.

    Returns:
        Each key's value: ``None`` when it is absent, ``null`` or ``""``.

    Raises:
        UnreadableFieldError: ``item`` isn't an object, or a key's value can't be read.
        TypeError: A key names a field of ``model`` whose value isn't text.

    Example:
        >>> from greenrobin_stocks._models.base import Model, text_field
        >>> class Order(Model):
        ...     state: str | None = text_field()
        ...     cancel: str | None = text_field()
        >>> read_keys(Order, {"state": "filled", "cancel": None, "fees": "x"}, "state", "cancel")
        {'state': 'filled', 'cancel': None}
    """
    partial = build(model, {key: item.get(key) for key in keys} if isinstance(item, dict) else item)
    values: dict[str, str | None] = {}
    for key in keys:
        value = getattr(partial, key)
        if value is not None and not isinstance(value, str):
            msg = f"{model.__name__}.{key} isn't a text field"
            raise TypeError(msg)
        values[key] = value
    return values


def read_key(model: type[Model], item: JSONValue, key: str) -> str | None:
    """Read only ``key`` of ``item``, as :func:`read_keys` reads it, and return its value.

    Args:
        model: The model the list's records are read into.
        item: One record, as parsed from JSON.
        key: The field to read, a text field of ``model``.

    Returns:
        The key's value: ``None`` when it is absent, ``null`` or ``""``.

    Raises:
        UnreadableFieldError: ``item`` isn't an object, or the key's value can't be read.
        TypeError: The key names a field of ``model`` whose value isn't text.

    Example:
        >>> from greenrobin_stocks._models.base import Model, text_field
        >>> class Order(Model):
        ...     state: str | None = text_field()
        >>> read_key(Order, {"state": "filled", "fees": "x"}, "state")
        'filled'
    """
    return read_keys(model, item, key)[key]
