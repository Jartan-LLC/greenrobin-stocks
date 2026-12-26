"""Helpers the banking sub-packages' tests share: docstring text, logs and amount messages."""

import inspect
import logging
from decimal import Decimal

import pytest

from tests.conftest import HttpMock


def flat_doc(obj: object) -> str:
    """An object's docstring with every run of whitespace made one space."""
    return " ".join((inspect.getdoc(obj) or "").split())


def watch_logs(caplog: pytest.LogCaptureFixture) -> None:
    """Capture every record of the package, from DEBUG up."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")


def package_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    """The captured records of any ``greenrobin_stocks`` logger."""
    return [r for r in caplog.records if r.name.startswith("greenrobin_stocks")]


def assert_refused_quietly(
    error: BaseException, http: HttpMock, caplog: pytest.LogCaptureFixture, *, own: bool = True
) -> None:
    """A refusal sent nothing and logged nothing; one of the area's own chains nothing.

    The numeric-input rule's errors (``own=False``) come from ``_inputs.numeric_input``,
    which keeps the decimal module's signal as context and suppresses it from the traceback.
    """
    assert http.calls == []
    assert package_records(caplog) == []
    assert error.__cause__ is None
    if own:
        assert error.__context__ is None


def zero_message(amount: object) -> str:
    """The ``ValueError`` an amount not above zero raises, showing it in plain form."""
    return f"amount must be greater than zero, not {format(Decimal(str(amount)), 'f')}"


def places_message(amount: object) -> str:
    """The ``ValueError`` an amount with more than two places raises, showing it in plain form."""
    return (
        f"amount is {format(Decimal(str(amount)), 'f')}, but a transfer amount takes at most 2 "
        "decimal places as written; the library doesn't round it"
    )
