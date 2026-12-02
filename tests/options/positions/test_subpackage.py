"""The ``_positions`` sub-package: its exports, mixins, imports and names.

Each check asserts this sub-package's own names, by subset, never a full list other code
extends.
"""

import ast
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _options
from greenrobin_stocks._core import REMOVED_NAMES, AsyncCore, SyncCore
from greenrobin_stocks._options import _positions
from tests.client.test_core_imports import imported
from tests.client.test_seam import is_slot_import_forbidden

pytestmark = pytest.mark.unit

POSITIONS_DIR = Path(_positions.__file__).parent
POSITIONS_MODULES = sorted(POSITIONS_DIR.glob("*.py"))
EXPORTS = (
    "OptionPosition",
    "OptionAggregatePosition",
    "OptionAggregatePositionLeg",
    "OptionHistoricalBar",
    "OptionHistoricalsKeywords",
)
METHODS = (
    "get_all_option_positions",
    "get_open_option_positions",
    "get_aggregate_positions",
    "get_aggregate_open_positions",
    "get_events",
    "get_option_historicals",
)
PRIVATE_HELPERS = (
    "position_list",
    "account_positions",
    "option_events",
    "option_history",
    "check_history_options",
    "history_bars",
)


def test_the_exports_are_listed_in_the_contracts_order():
    positions = [_positions.__all__.index(name) for name in EXPORTS]

    assert positions == sorted(positions)
    assert set(EXPORTS) <= set(greenrobin_stocks.__all__)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_is_a_class_of_the_sub_package_resolving_from_the_root(name: str):
    exported = getattr(_positions, name)

    assert isinstance(exported, type)
    assert getattr(greenrobin_stocks, name) is exported


def test_the_series_model_is_private():
    for namespace in (_positions, _options, greenrobin_stocks):
        assert "OptionHistoricalSeries" not in namespace.__all__


@pytest.mark.parametrize(
    ("client", "mixin", "core"),
    [
        (Client, _positions.SyncMethods, SyncCore),
        (AsyncClient, _positions.AsyncMethods, AsyncCore),
    ],
    ids=["Client", "AsyncClient"],
)
def test_the_mixins_are_in_the_clients_and_define_the_six_methods(
    client: type, mixin: type, core: type
):
    assert issubclass(mixin, core)
    assert mixin in client.__mro__
    for name in METHODS:
        assert name in vars(mixin), name


def test_the_sub_package_keeps_no_state_and_no_settings():
    assert not hasattr(_positions, "construct")
    assert not hasattr(_positions, "CLIENT_DOC")


@pytest.mark.parametrize("name", PRIVATE_HELPERS)
def test_the_slot_re_imports_nothing_from_the_sub_package(name: str):
    assert not hasattr(_options, name)


@pytest.mark.parametrize("path", POSITIONS_MODULES, ids=lambda p: p.name)
def test_no_module_imports_the_clients_the_root_a_public_module_logging_or_a_wrong_path(path: Path):
    names = list(imported(path))

    assert [name for name in names if is_slot_import_forbidden(name)] == []
    assert "logging" not in names
    assert [
        name
        for name in names
        if name.startswith("greenrobin_stocks._market_data")
        and name != "greenrobin_stocks._market_data"
    ] == []
    assert [
        name
        for name in names
        if name.startswith("greenrobin_stocks._options")
        and name != "greenrobin_stocks._options._lookups"
        and not name.startswith("greenrobin_stocks._options._positions.")
    ] == []


def module_level_names(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


@pytest.mark.parametrize("path", POSITIONS_MODULES, ids=lambda p: p.name)
def test_no_module_level_name_is_a_3_4_16_inventory_name(path: Path):
    assert module_level_names(path) & set(REMOVED_NAMES) == set()


REMOVED = "get_market_options"


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_neither_client_class_has_get_market_options(cls: type):
    with pytest.raises(AttributeError):
        getattr(cls, REMOVED)
    assert REMOVED not in dir(cls)


def test_neither_harness_client_has_get_market_options(client: Client):
    with pytest.raises(AttributeError):
        getattr(client, REMOVED)
