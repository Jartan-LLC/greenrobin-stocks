"""Helpers the banking sub-packages' tests share: docstring text and log capture."""

import inspect
import logging
import re

import pytest

from tests.conftest import HttpMock


def flat_doc(obj: object) -> str:
    """An object's docstring with every run of whitespace made one space."""
    return " ".join((inspect.getdoc(obj) or "").split())


def raises_entries(function: object) -> dict[str, str]:
    """Each entry of ``function``'s ``Raises:`` section, by exception name, flattened."""
    doc = inspect.getdoc(function) or ""
    section = re.split(r"\n(?=\S)", doc.split("\nRaises:\n", 1)[1], maxsplit=1)[0]
    parts = re.split(r"^    (\w+):", section, flags=re.MULTILINE)
    return {
        name: " ".join(text.split()) for name, text in zip(parts[1::2], parts[2::2], strict=True)
    }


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

    The numeric-input rule's errors (``own=False``) come from ``_models.numeric_input``,
    which keeps the decimal module's signal as context and suppresses it from the traceback.
    """
    assert http.calls == []
    assert package_records(caplog) == []
    assert error.__cause__ is None
    if own:
        assert error.__context__ is None
