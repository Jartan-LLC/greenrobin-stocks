"""The argument checks of the futures slot: symbols and ids, as they go into a URL.

The reads run them before their first request; nothing here sends one.
"""

from collections.abc import Iterable
from typing import TypeAlias, cast

# One contract id, or several, as a batched quote read's ``contract_ids`` takes them.
ContractIds: TypeAlias = str | Iterable[str]

# A symbol or id never holds these. Each of ``/ ? # ,`` would change the URL or the
# comma-separated list, a server that decodes ``%`` before resolving the path would read
# ``%2e%2e`` as ``..``, and one that takes ``\`` for ``/`` would read ``a\..\b`` as ``b``.
_REFUSED = ("/", "?", "#", ",", "%", "\\")
# httpx2 resolves these as path segments, so the URL would name the parent resource.
_DOT_SEGMENTS = (".", "..")


def checked_identifier(value: object, argument: str, *, shown: bool = False) -> str:
    """Return a symbol or id trimmed, as it goes into a URL path or a comma-separated list.

    Example:
        >>> checked_identifier("  f0f0f0f0-0000-4000-8000-0000000000d1 ", "contract_id")
        'f0f0f0f0-0000-4000-8000-0000000000d1'
        >>> checked_identifier("..", "contract_id")
        Traceback (most recent call last):
        ...
        ValueError: contract_id must not be '.' or '..'
        >>> checked_identifier("ES Z26", "symbol", shown=True)
        Traceback (most recent call last):
        ...
        ValueError: symbol must hold no whitespace or control character, not 'ES Z26'

    Args:
        value: The caller's value.
        argument: The argument's name, for the messages.
        shown: Whether a refusal for a character shows the value. An id's refusal doesn't:
            the futures and event-contract accounts hold account numbers beside their ids,
            and one written with a space fails the rule.

    Returns:
        ``value`` without its surrounding whitespace.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty or blank, holds whitespace, a control character, a
            backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``.
    """
    if not isinstance(value, str):
        msg = f"{argument} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    trimmed = value.strip()
    if not trimmed:
        msg = f"{argument} must not be empty or blank"
        raise ValueError(msg)
    if any(character in trimmed for character in _REFUSED):
        msg = f"{argument} must hold none of {' '.join(_REFUSED)}{_ending(value, shown)}"
        raise ValueError(msg)
    # httpx2 refuses a control character in a URL path with its own InvalidURL, not a ValueError.
    if any(character.isspace() or not character.isprintable() for character in trimmed):
        msg = f"{argument} must hold no whitespace or control character{_ending(value, shown)}"
        raise ValueError(msg)
    if trimmed in _DOT_SEGMENTS:
        msg = f"{argument} must not be '.' or '..'"
        raise ValueError(msg)
    return trimmed


def _ending(value: str, shown: bool) -> str:
    # The base class's own method, so a subclass can't change the message or raise.
    return f", not {str.__repr__(value)}" if shown else "; the value isn't shown"


def checked_symbol(symbol: object) -> str:
    """Return a contract symbol trimmed and upper-cased, as it is sent.

    Raises:
        TypeError: ``symbol`` isn't a ``str``.
        ValueError: As ``checked_identifier`` raises it.
    """
    return checked_identifier(symbol, "symbol", shown=True).upper()


def checked_contract_id(contract_id: object, argument: str = "contract_id") -> str:
    """Return a contract id trimmed and lower-cased, as it is sent.

    Raises:
        TypeError: ``contract_id`` isn't a ``str``.
        ValueError: As ``checked_identifier`` raises it.
    """
    return checked_identifier(contract_id, argument).lower()


def checked_contract_ids(contract_ids: object, argument: str = "contract_ids") -> list[str]:
    """Return the distinct ids asked, each as ``checked_contract_id`` sends it, in first-asked order.

    A ``str`` is one id; any other iterable is read once, in order.

    Raises:
        TypeError: ``contract_ids`` is neither a ``str`` nor iterable, or an item isn't a
            ``str``; the message names the item's position.
        ValueError: An item is refused as ``checked_identifier`` refuses it.
    """
    if isinstance(contract_ids, str):
        return [checked_contract_id(contract_ids, argument)]
    if not isinstance(contract_ids, Iterable):
        msg = f"{argument} must be a str or an iterable of str, not {type(contract_ids).__name__}"
        raise TypeError(msg)
    ids: dict[str, None] = {}
    for index, item in enumerate(cast("Iterable[object]", contract_ids)):
        ids[checked_contract_id(item, f"{argument}[{index}]")] = None
    return list(ids)
