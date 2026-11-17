"""``Account.is_ira``'s shape, its docstring and the reference page (AC-001-4)."""

import importlib.util
import inspect
import typing
from pathlib import Path

import pytest

from greenrobin_stocks import Account
from greenrobin_stocks._models.base import build
from tests.accounts.ira.support import entries
from tests.client.test_reference_page import build_page, sections, words

pytestmark = pytest.mark.unit

SUMMARY = "Whether the account is an IRA, read from brokerage_account_type alone."
RULES = (
    "True when brokerage_account_type is ira_traditional or ira_roth, the two values the "
    "library knows as IRAs, matched exactly.",
    "False for any other value, whose text stays readable as brokerage_account_type.",
    "None when Robinhood sends no type: the field is absent, null or empty.",
    "The default account never depends on an account's type: it is the account Robinhood "
    "marks as the default, IRA or not.",
)
CLASS_SENTENCE = "is_ira says whether the account is an IRA."


def is_ira() -> property:
    attribute = vars(Account)["is_ira"]
    assert isinstance(attribute, property)
    return attribute


# IRA-PROPERTY: a read-only property typed bool | None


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


# AC-001-4: documented by the property, not under the class's Attributes


def test_the_docstring_states_the_three_cases_and_the_default_rule():
    doc = words(inspect.getdoc(is_ira()) or "")

    assert doc.startswith(words(SUMMARY))
    for sentence in RULES:
        assert words(sentence) in doc, sentence


def test_the_class_docstring_mentions_is_ira_but_does_not_list_it_as_a_field():
    doc = inspect.getdoc(Account) or ""
    prose, attributes = doc.split("Attributes:", 1)

    assert words(CLASS_SENTENCE) in words(prose)
    assert "is_ira" not in attributes


SPHINX = pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)


@SPHINX
def test_the_reference_page_documents_is_ira_in_the_account_section(tmp_path: Path):
    page = sections(build_page(tmp_path, "greenrobin_stocks"))
    section = page["greenrobin_stocks.Account"]

    assert "is_ira" in section
    text = words(section)
    for sentence in (SUMMARY, *RULES):
        assert words(sentence) in text, sentence
