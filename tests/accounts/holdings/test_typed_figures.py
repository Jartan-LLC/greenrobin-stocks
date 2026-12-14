"""Holdings built from their typed figures, priced without a catch, the account carried once.

The figure cases run on both clients through the harness and pin today's values, ``.raw``
and messages at the edges of the written form: a figure whose exponent is positive reads as
its plain form, and one past the number kind's exponent bound can't be read. The structural
cases read the source: no builder writes a figure out and parses it back, ``_price`` catches
nothing, and ``AccountRecords`` holds the account once.
"""

import ast
import dataclasses
import inspect
import textwrap
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, UnreadableFieldError
from greenrobin_stocks._accounts._holdings import assembly
from greenrobin_stocks._accounts._holdings.assembly import AccountRecords
from greenrobin_stocks._accounts._records.dividends import summarize_dividends
from greenrobin_stocks._accounts._records.summary import account_summary
from tests.accounts.holdings.test_values import ACCOUNT, PORTFOLIO, POSITION, one_holding
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit


def called_names(function: Callable[..., Any]) -> set[str]:
    """The names ``function``'s body calls, by name or as an attribute."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.add(node.func.attr)
    return names


# Today's values at the edges of the written form


def test_a_positive_exponent_reads_as_its_plain_form(client: Client, http: HttpMock):
    result = one_holding(
        client,
        http,
        position_fields={**POSITION, "quantity": "1E+2"},
        portfolio_fields=PORTFOLIO,
        account_fields=ACCOUNT,
        price="5",
    )

    assert repr(result.quantity) == "Decimal('100')"
    assert repr(result.equity) == "Decimal('500')"
    assert repr(result.equity_change) == "Decimal('100')"
    assert (result.raw["quantity"], result.raw["equity"], result.raw["equity_change"]) == (
        "100",
        "500",
        "100",
    )


def test_a_figure_past_the_exponent_bound_is_refused_naming_the_field(
    client: Client, http: HttpMock
):
    with pytest.raises(UnreadableFieldError, match=r"^Holding\.equity: expected a decimal number$"):
        one_holding(
            client,
            http,
            position_fields={**POSITION, "quantity": "1E+600"},
            portfolio_fields=PORTFOLIO,
            account_fields=ACCOUNT,
            price="1E+600",
        )


# No figure parsed back, no catch, the account once


@pytest.mark.parametrize(
    "builder",
    [
        pytest.param(assembly.build_holding, id="build_holding"),
        pytest.param(account_summary, id="account_summary"),
        pytest.param(summarize_dividends, id="summarize_dividends"),
    ],
)
def test_each_builder_builds_from_the_typed_figures(builder: Callable[..., Any]):
    names = called_names(builder)

    assert names.isdisjoint({"build", "written"})
    assert "build_from_figures" in names


def test_the_price_is_read_without_catching():
    tree = ast.parse(textwrap.dedent(inspect.getsource(assembly._price)))

    assert not [node for node in ast.walk(tree) if isinstance(node, ast.Try)]


def test_the_account_records_hold_the_account_once():
    assert [field.name for field in dataclasses.fields(AccountRecords)] == ["account", "portfolio"]
