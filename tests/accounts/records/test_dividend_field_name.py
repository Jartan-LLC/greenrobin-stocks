"""The name of the first listed dividend's amount on the dividend summary and the holding.

The field once named ``total_dividend`` holds one dividend's amount, not a total, so it is
``first_dividend_amount`` on both models, with no alias under the old name. This is the one
module outside the guide and the changelog that names the old field. The values each model
carries are held by ``tests/accounts/records/test_dividends.py`` and
``tests/accounts/holdings/test_dividends.py``; the docstring checks here are structure only.
"""

import inspect
import re
from pathlib import Path

import pytest

from greenrobin_stocks import DividendSummary, StockHolding
from greenrobin_stocks._models.base import Model, declared_fields
from tests.docs_build import WITHOUT_DOCS

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[3]
OLD = "total_dividend"
NEW = "first_dividend_amount"
MODELS = pytest.mark.parametrize("model", [DividendSummary, StockHolding])
ONE_ACCOUNT = "### Read holdings and account profiles as models of one account"


def attributes_entry(model: type[Model], name: str) -> re.Match[str] | None:
    """The line of ``model``'s docstring opening an Attributes entry for ``name``."""
    return re.search(rf"^ +{name}: ", inspect.getdoc(model) or "", re.MULTILINE)


@MODELS
def test_both_models_name_the_first_listed_amount_first_dividend_amount(model: type[Model]):
    fields = declared_fields(model)

    assert NEW in fields
    assert OLD not in fields
    assert not hasattr(model, OLD)


@MODELS
def test_each_models_docstring_has_an_attributes_entry_for_first_dividend_amount(
    model: type[Model],
):
    assert attributes_entry(model, NEW)
    assert attributes_entry(model, OLD) is None


@pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/")
def test_the_guides_one_account_section_names_the_old_and_new_field():
    guide = (ROOT / "docs" / "migrating.md").read_text(encoding="utf-8")
    body = re.split(r"^#{1,3} ", guide.split(f"\n{ONE_ACCOUNT}\n", 1)[1], flags=re.MULTILINE)[0]

    assert f"`{OLD}`" in body
    assert f"`{NEW}`" in body
