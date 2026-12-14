"""``Account.is_ira``'s shape, its docstring and the reference page."""

import importlib.util
import inspect
import typing

import pytest

from greenrobin_stocks import Account
from greenrobin_stocks._models.base import build
from tests.accounts.ira.support import entries
from tests.client.reference_page_support import words

pytestmark = pytest.mark.unit


def is_ira() -> property:
    attribute = vars(Account)["is_ira"]
    assert isinstance(attribute, property)
    return attribute


# is_ira is a read-only property typed bool | None


def test_is_ira_is_a_property_with_no_setter():
    assert is_ira().fset is None
    assert is_ira().fdel is None


def test_is_ira_returns_bool_or_none():
    assert is_ira().fget is not None
    assert typing.get_type_hints(is_ira().fget)["return"] == bool | None


def test_assigning_is_ira_raises():
    account = build(Account, entries()[1])

    with pytest.raises(AttributeError):
        setattr(account, "is_ira", False)  # noqa: B010 -- the attribute has no setter to type-check

    assert account.is_ira is True


# Documented by the property, not under the class's Attributes


def test_the_class_docstring_mentions_is_ira_but_does_not_list_it_as_a_field():
    doc = inspect.getdoc(Account) or ""
    prose, attributes = doc.split("Attributes:", 1)

    assert "is_ira" in prose
    assert "is_ira" not in attributes


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@SPHINX
def test_the_reference_page_documents_is_ira_in_the_account_section(reference_page: dict[str, str]):
    section = reference_page["greenrobin_stocks.Account"]

    assert "is_ira" in section
    assert words((inspect.getdoc(is_ira()) or "").splitlines()[0]) in words(section)
