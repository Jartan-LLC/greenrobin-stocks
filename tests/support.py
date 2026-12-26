"""Support every test package shares: one definition each, imported by its users.

- ``REMOVED`` and ``edited``: a payload field set to ``REMOVED`` is left out.
- ``posix_only``: the one marker that skips a test on Windows.
- ``ANSWER_CLAUSE``: the clause ending a message about an answer of Robinhood's the library can't
  use.
- ``encoded_last``: an account number spelled with its last character percent-encoded.
- The lettered-account set: synthetic account numbers holding letters, as some Robinhood
  accounts are numbered. Fixture files and expected requests hold these values, so they stay.
- ``documentation_url``: the published guide's base URL, read when a test runs, not at import.
- ``ReprRaises``: a ``str`` whose own ``__repr__`` raises, for messages that show a value.
- ``BUG_CLAUSE``: the clause ending a message only a bug in the library can raise, and
  ``BUG_PATTERN``, the same clause escaped for ``pytest.raises(match=...)``.
- ``order_id_refusal`` and ``ref_id_refusal``: the exact message refusing an order id or a
  ``ref_id``.
- ``Masked``: a ``str`` whose own ``__repr__`` hides its value, for pinning a message that shows
  the plain ``str`` repr.
"""

import importlib.metadata
import re
import sys
from typing import Any

import pytest

# Passed to a payload builder for a key it leaves out.
REMOVED: Any = object()

# Written out rather than read from the package's constant, so a wrong URL there fails the pins.
ANSWER_CLAUSE = (
    "Robinhood may have changed its API: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)

LETTERED = "5QR00002"
LETTERED_LOWER = "5qr00002"
LETTERED_QR1 = "5QR00001"
LETTERED_QR9 = "5QR90001"
LETTERED_RX = "5RX00001"

# Written out rather than read from the package's constant, so a wrong URL there fails the pins.
BUG_CLAUSE = (
    "this is a bug in greenrobin-stocks: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)
# Without the "; " that joins the clause to a message, as the package's constant leaves it out.
BUG_PATTERN = re.escape(BUG_CLAUSE)


def edited(payload: dict[str, Any], /, **fields: object) -> dict[str, Any]:
    """Return ``payload`` with ``fields`` set, or left out where the value is ``REMOVED``."""
    for name, value in fields.items():
        if value is REMOVED:
            payload.pop(name, None)
        else:
            payload[name] = value
    return payload


def posix_only(reason: str) -> pytest.MarkDecorator:
    """Return a marker that skips the test on Windows, giving ``reason``."""
    return pytest.mark.skipif(sys.platform == "win32", reason=reason)


def encoded_last(number: str) -> str:
    """``number`` with its last character percent-encoded: the same number once decoded."""
    return f"{number[:-1]}%{ord(number[-1]):02X}"


class ReprRaises(str):
    """A ``str`` whose own ``__repr__`` raises."""

    __slots__ = ()

    def __repr__(self) -> str:
        raise RuntimeError


def documentation_url() -> str:
    """Return the published guide's base URL, which an installed package can reach."""
    return dict(
        entry.split(", ", 1)
        for entry in importlib.metadata.metadata("greenrobin-stocks").get_all("Project-URL", [])
    )["Documentation"]


def order_id_refusal(order_id: str) -> str:
    """Return the exact message refusing a ``str`` that can't be an order id."""
    return f"order_id must be one or more ASCII letters, digits or '-', not {order_id!r}"


def ref_id_refusal(value: object) -> str:
    """Return the exact message refusing a ``ref_id``: its type for a non-str, else its value."""
    if isinstance(value, str):
        return (
            "ref_id must be a UUID in lower case with hyphens, as str(uuid.uuid4()) writes it, "
            f"not {value!r}"
        )
    return f"ref_id must be a str or None, not {type(value).__name__}"


class Masked(str):
    """A ``str`` whose ``__repr__`` returns ``<masked>`` instead of its value."""

    def __repr__(self) -> str:
        return "<masked>"
