"""Support every test package shares: one definition each, imported by its users.

- ``REMOVED`` and ``edited``: a payload field set to ``REMOVED`` is left out.
- ``posix_only``: the one marker that skips a test on Windows.
- ``encoded_last``: an account number spelled with its last character percent-encoded.
- The lettered-account set: synthetic account numbers holding letters, as some Robinhood
  accounts are numbered. Fixture files and expected requests hold these values, so they stay.
- ``documentation_url``: the published guide's base URL, read when a test runs, not at import.
- ``ReprRaises``: a ``str`` whose own ``__repr__`` raises, for messages that show a value.
"""

import importlib.metadata
import sys
from typing import Any

import pytest

# Passed to a payload builder for a key it leaves out.
REMOVED: Any = object()

LETTERED = "5QR00002"
LETTERED_LOWER = "5qr00002"
LETTERED_QR1 = "5QR00001"
LETTERED_QR9 = "5QR90001"
LETTERED_RX = "5RX00001"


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
