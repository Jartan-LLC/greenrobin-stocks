"""The text checks: a non-empty ``str``, or ``None`` too for the optional one, refused otherwise
with a message naming the parameter.
"""

import pytest

from greenrobin_stocks._inputs.text_input import check_optional_text, check_text

pytestmark = pytest.mark.unit


# The optional text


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


# The required text


@pytest.mark.parametrize("value", ["Tech", " My List ", "x"])
def test_the_text_check_passes_a_text_through_unchanged(value: str):
    assert check_text("name", value) is value


@pytest.mark.parametrize(
    "value", [None, 1, b"Tech", ["Tech"]], ids=["none", "int", "bytes", "list"]
)
def test_the_text_check_refuses_a_non_string(value: object):
    with pytest.raises(TypeError, match=rf"^new_name must be a str, not {type(value).__name__}$"):
        check_text("new_name", value)


def test_the_text_check_refuses_an_empty_text():
    with pytest.raises(ValueError, match=r"^name must not be empty$"):
        check_text("name", "")
