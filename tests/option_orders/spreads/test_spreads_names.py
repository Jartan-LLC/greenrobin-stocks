"""The sub-package's names and the structure rules its modules keep (PD-2, PD-4, PD-9).

The source rules are read from every module of ``_spreads/`` with ``ast``: no logging, no
import outside the providers the architecture lists, ``try`` only in the resolver, effects
only in the routines' modules, no copy of a placement name, no size-rule ``noqa`` beyond
``PLR0913`` with its reason, and no module-level name from the 3.4.16 inventory (R-35).
"""

import ast
import importlib
import re
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._option_orders import _spreads
from greenrobin_stocks._option_orders._spreads import legs
from tests.client.test_core_imports import imported, within
from tests.option_orders.spreads.support import METHOD_NAMES

pytestmark = pytest.mark.unit

PACKAGE = "greenrobin_stocks._option_orders._spreads"
MODULES = sorted(Path(_spreads.__file__).parent.glob("*.py"))

# Each CONTRACT and plan-frozen name, with the module that defines it.
NAMES = {
    "legs": [
        "LEG_KEYS",
        "RENAMED_LEG_KEYS",
        "CONTRACT_KEYS",
        "SpreadLeg",
        "SpreadSpec",
        "spread_order",
        "read_legs",
        "check_leg",
        "check_distinct_targets",
    ],
    "resolution": ["resolve_spread_legs", "check_distinct_options", "found_option_urls"],
    "underlying": ["check_leg_underlyings"],
    "pipeline": ["place_spread"],
    "methods": ["SyncMethods", "AsyncMethods"],
}

# Placement's CONTRACT names, which no module here defines again.
PLACEMENT_NAMES = {
    "POSITION_EFFECTS",
    "DIRECTIONS",
    "SIDES",
    "OPTION_TYPES",
    "TIMES_IN_FORCE",
    "Side",
    "OrderKind",
    "check_whole_quantity",
    "check_price",
    "check_choice",
    "check_direction_for_side",
    "check_tick",
    "ContractTarget",
    "IdTarget",
    "SingleLegSpec",
    "OrderLeg",
    "build_order_body",
    "new_ref_id",
    "send_option_order",
    "find_option",
    "place_single_leg",
}

ALLOWED_PROVIDERS = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._accounts",
    "greenrobin_stocks._options",
    "greenrobin_stocks._market_data",
    "greenrobin_stocks._models",
    "greenrobin_stocks._option_orders._placement",
    "greenrobin_stocks._option_orders._history",
    PACKAGE,
)
STDLIB_ALLOWED = {"collections.abc", "dataclasses", "decimal", "typing"}

SIZE_NOQA = re.compile(r"noqa:[^\n]*\b(PLR0911|PLR0912|PLR0915|C901)\b")
PLR0913_NOQA = re.compile(r"noqa: PLR0913(?P<reason>[^\n]*)")
PLR0913_REASONS = {
    " -- arguments fixed by the convention (A-1, A-4, #59)",
    " -- one argument per order_option_spread parameter (A-1, A-4, #59)",
}


def tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def defined_names(path: Path) -> set[str]:
    """Every name a module binds at its top level by assignment or definition."""
    names: set[str] = set()
    for node in tree(path).body:
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def test_the_scan_reads_every_module():
    assert {path.stem for path in MODULES} >= {"__init__", *NAMES}


@pytest.mark.parametrize(
    ("module", "name"), [(module, name) for module, names in NAMES.items() for name in names]
)
def test_each_name_is_defined_by_its_module(module: str, name: str):
    defining = importlib.import_module(f"{PACKAGE}.{module}")

    assert name in defined_names(Path(defining.__file__ or ""))


def test_the_rule_and_the_mixins_are_re_imported_by_the_sub_package():
    from greenrobin_stocks._option_orders._spreads import methods, underlying  # noqa: PLC0415

    assert _spreads.check_leg_underlyings is underlying.check_leg_underlyings
    assert _spreads.SyncMethods is methods.SyncMethods
    assert _spreads.AsyncMethods is methods.AsyncMethods


def test_the_leg_keys_are_the_contracts():
    assert legs.LEG_KEYS == (
        "expiration_date",
        "strike",
        "option_type",
        "option_id",
        "effect",
        "action",
        "ratio_quantity",
    )
    assert dict(legs.RENAMED_LEG_KEYS) == {
        "expirationDate": "expiration_date",
        "optionType": "option_type",
    }


def test_the_sub_package_exports_nothing_and_adds_no_client_section():
    assert _spreads.__all__ == []
    assert _spreads.CLIENT_DOC == ""


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_composed_clients_carry_the_three_methods(cls: type):
    assert set(METHOD_NAMES) <= set(dir(cls))


# Source rules


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_no_module_logs(path: Path):
    assert "logging" not in set(imported(path))


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_each_module_imports_only_the_listed_providers_and_stdlib(path: Path):
    refused = [
        name
        for name in imported(path)
        if name not in STDLIB_ALLOWED
        and not any(within(name, provider) for provider in ALLOWED_PROVIDERS)
    ]

    assert refused == []


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_only_the_resolver_has_a_try(path: Path):
    tries = [node for node in ast.walk(tree(path)) if isinstance(node, ast.Try | ast.TryStar)]

    assert bool(tries) is (path.name == "resolution.py")


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_only_the_routines_modules_yield(path: Path):
    yields = [node for node in ast.walk(tree(path)) if isinstance(node, ast.Yield | ast.YieldFrom)]

    assert bool(yields) is (path.name in {"resolution.py", "underlying.py", "pipeline.py"})


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_no_module_defines_a_placement_name_again(path: Path):
    assert defined_names(path) & PLACEMENT_NAMES == set()


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_no_module_level_name_is_a_removed_name(path: Path):
    assert defined_names(path) & REMOVED_NAMES == set()


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_no_size_noqa_but_plr0913_with_its_reason(path: Path):
    source = path.read_text(encoding="utf-8")

    assert not SIZE_NOQA.search(source)
    for found in PLR0913_NOQA.finditer(source):
        assert found["reason"] in PLR0913_REASONS, found[0]
