"""Where the index names live, the docstrings of the methods taking them, ``indexes.py``'s imports.

Each check asserts the index path's own names only, never a full list other code extends.
"""

import ast
import inspect
from pathlib import Path

import pytest

import greenrobin_stocks
import greenrobin_stocks._options as slot
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core.removed import REMOVED_NAMES
from greenrobin_stocks._options import _lookups, _quotes
from greenrobin_stocks._options._lookups import indexes
from tests.client.test_core_imports import imported
from tests.client.test_seam import is_slot_import_forbidden
from tests.options.index.payloads import INDEX_SYMBOLS

pytestmark = pytest.mark.unit

INDEXES_PY = Path(indexes.__file__)
NAMES = ("is_index_symbol", "index_chain_ids")
CLIENTS = pytest.mark.parametrize("client", [Client, AsyncClient], ids=["Client", "AsyncClient"])
# Every public method that takes a ticker, so each must say it takes an index too.
METHODS = (
    "get_chains",
    "find_tradable_options",
    "get_option_instrument_data",
    "get_option_market_data",
    "get_option_historicals",
    "find_options_by_expiration",
    "find_options_by_strike",
    "find_options_by_expiration_and_strike",
    "find_options_by_specific_profitability",
)
# The methods besides get_chains whose call, or a sibling's, raises on a contract two chains list.
AMBIGUITY_METHODS = (
    "find_tradable_options",
    "get_option_instrument_data",
    "get_option_market_data",
    "get_option_historicals",
)


def doc_of(client: type, method: str) -> str:
    """The method's docstring with its whitespace runs made single spaces."""
    doc = inspect.getdoc(getattr(client, method))
    assert doc is not None
    return " ".join(doc.split())


@pytest.mark.parametrize("name", NAMES)
def test_each_name_is_one_object_on_the_slot(name: str):
    assert getattr(slot, name) is getattr(indexes, name)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    "module", [greenrobin_stocks, slot, _lookups, _quotes], ids=lambda m: m.__name__
)
def test_neither_name_is_exported(name: str, module: object):
    assert name not in module.__all__  # type: ignore[attr-defined]


@pytest.mark.parametrize("method", METHODS)
@CLIENTS
def test_each_docstring_names_the_five_index_symbols(client: type, method: str):
    doc = doc_of(client, method)
    assert [symbol for symbol in INDEX_SYMBOLS if symbol not in doc] == []


@CLIENTS
def test_get_chains_states_which_chain_an_index_gives(client: type):
    doc = doc_of(client, "get_chains")
    assert "whose symbol is the index's own" in doc
    assert "AmbiguousOptionError" in doc


@pytest.mark.parametrize("method", AMBIGUITY_METHODS)
@CLIENTS
def test_the_other_docstrings_name_the_several_chain_ambiguity(client: type, method: str):
    doc = doc_of(client, method)
    assert "AmbiguousOptionError" in doc
    assert "chains" in doc


# indexes.py's imports and names


def test_indexes_imports_neither_logging_nor_the_lookups_that_import_it():
    names = list(imported(INDEXES_PY))
    assert [name for name in names if is_slot_import_forbidden(name)] == []
    forbidden = {
        "logging",
        "greenrobin_stocks._options",
        "greenrobin_stocks._options._lookups",
        "greenrobin_stocks._options._lookups.chains",
        "greenrobin_stocks._options._lookups.search",
        "greenrobin_stocks._options._lookups.by_id",
        "greenrobin_stocks._options._lookups.methods",
    }
    assert [name for name in names if name in forbidden] == []
    assert [name for name in names if name.startswith("greenrobin_stocks._options._q")] == []
    assert [name for name in names if name.startswith("greenrobin_stocks._options._p")] == []
    assert [
        name
        for name in names
        if name.startswith("greenrobin_stocks._market_data")
        and name != "greenrobin_stocks._market_data"
    ] == []


def test_indexes_defines_no_3_4_16_name():
    defined: set[str] = set()
    for node in ast.parse(INDEXES_PY.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef | ast.ClassDef):
            defined.add(node.name)
        elif isinstance(node, ast.Assign):
            defined |= {target.id for target in node.targets if isinstance(target, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            defined.add(node.target.id)
    assert "is_index_symbol" in defined
    assert defined & REMOVED_NAMES == set()
