"""The optional-text check: ``None``, or a non-empty ``str``, refused otherwise with a message."""

import pytest

from greenrobin_stocks._inputs.text_input import check_optional_text

pytestmark = pytest.mark.unit


def test_none_passes_as_none():
    assert check_optional_text("doctype", None) is None


@pytest.mark.parametrize("value", ["x", " account_statement "])
def test_a_text_passes_through_unchanged(value: str):
    assert check_optional_text("doctype", value) is value


@pytest.mark.parametrize("value", [5, b"x", ["x"]], ids=["int", "bytes", "list"])
def test_a_non_string_is_refused(value: object):
    with pytest.raises(
        TypeError, match=rf"^doctype must be a str or None, not {type(value).__name__}$"
    ):
        check_optional_text("doctype", value)


def test_an_empty_text_is_refused():
    with pytest.raises(ValueError, match=r"^doctype must not be empty$"):
        check_optional_text("doctype", "")
