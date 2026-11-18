"""The order methods' docstrings state the index rules (CAP-004 AC-001-6, AC-002-6).

Phrases only, never a whole docstring, compared with whitespace collapsed so a rewrap doesn't
break them, on ``Client`` and ``AsyncClient``.
"""

import inspect

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.option_orders.index.payloads import (
    CONTRACT_METHODS,
    ID_METHODS,
    PRICED_METHODS,
    SINGLE_LEG_METHODS,
    SPREAD_METHODS,
)

pytestmark = pytest.mark.unit

CLIENTS = pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])

PHRASES: list[tuple[list[str], str]] = [
    (SINGLE_LEG_METHODS + SPREAD_METHODS, "SPX, NDX, VIX, RUT and XSP"),
    (CONTRACT_METHODS, "two of an index's chains"),
    (CONTRACT_METHODS, "``AmbiguousOptionError``"),
    (PRICED_METHODS, "own ticks"),
    (ID_METHODS, "an index option's id"),
    (SPREAD_METHODS, "chains the index lists"),
    (SPREAD_METHODS, "``indexes/``"),
    (SPREAD_METHODS, "whole number of cents"),
]
CASES = [
    pytest.param(name, phrase, id=f"{name}-{phrase}") for names, phrase in PHRASES for name in names
]


def words(text: str) -> str:
    return " ".join(text.split())


@CLIENTS
@pytest.mark.parametrize(("name", "phrase"), CASES)
def test_each_method_s_docstring_holds_its_index_phrase(cls: type, name: str, phrase: str):
    assert phrase in words(inspect.getdoc(getattr(cls, name)) or "")


@CLIENTS
@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_a_contract_method_points_an_ambiguous_index_contract_to_its_by_id_twin(
    cls: type, name: str
):
    assert f"``{name}_by_id``" in words(inspect.getdoc(getattr(cls, name)) or "")
