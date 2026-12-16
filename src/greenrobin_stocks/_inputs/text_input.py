"""The checks on a text a caller passes, such as a list's name or a document type.

Owned by no slot: the watchlists and the document downloads call them. Standard library only,
as the rest of the package.
"""


def check_text(parameter: str, value: object) -> str:
    """Return ``value`` unchanged when it is a non-empty ``str``; it isn't trimmed.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty.
    """
    if not isinstance(value, str):
        msg = f"{parameter} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    if not value:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)
    return value


def check_optional_text(parameter: str, value: object) -> str | None:
    """Return ``value`` when it is ``None`` or a non-empty ``str``; it isn't trimmed.

    Raises:
        TypeError: ``value`` is neither ``None`` nor a ``str``.
        ValueError: ``value`` is empty.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        msg = f"{parameter} must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)
    if not value:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)
    return value
