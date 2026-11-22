"""The sub-package's package-private names and the structure rules its modules keep.

The stage names are what ``_spreads`` imports from ``greenrobin_stocks._option_orders._placement``.
The source rules are read from every module of ``_placement/`` with ``ast``: no ``except``
but the send step's, which raises again, no logging, no import outside the allowed providers, effects only in
``pipeline``, no size-rule ``noqa`` beyond ``PLR0913`` with its reason, and no module-level
name from the 3.4.16 inventory.
"""

import ast
import importlib
import re
from pathlib import Path

import pytest

from greenrobin_stocks._core import REMOVED_NAMES
from greenrobin_stocks._option_orders import _placement
from tests.client.test_core_imports import imported, within

pytestmark = pytest.mark.unit

PACKAGE = "greenrobin_stocks._option_orders._placement"
MODULES = sorted(Path(_placement.__file__).parent.glob("*.py"))

# Each stage name, with the module that defines it.
STAGE_NAMES = {
    "checks": [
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
        "ContractTarget",
        "IdTarget",
        "SingleLegSpec",
        "RawContract",
        "SingleLegArgs",
        "single_leg_order",
    ],
    "ticks": ["check_tick"],
    "bodies": ["OrderLeg", "build_order_body", "new_ref_id"],
    "pipeline": ["find_option", "send_option_order", "place_single_leg"],
}

ALLOWED_PROVIDERS = (
    "greenrobin_stocks._core",
    "greenrobin_stocks._request",
    "greenrobin_stocks._models.numeric_input",
    "greenrobin_stocks._models.errors",
    "greenrobin_stocks._options",
    "greenrobin_stocks._accounts",
    "greenrobin_stocks._market_data",
    "greenrobin_stocks._option_orders._history",
    PACKAGE,
)
STDLIB_ALLOWED = {"collections.abc", "dataclasses", "decimal", "typing", "uuid"}

SIZE_NOQA = re.compile(r"noqa:[^\n]*\b(PLR0911|PLR0912|PLR0915|C901)\b")
PLR0913_NOQA = re.compile(r"noqa: PLR0913(?P<reason>[^\n]*)")
PLR0913_REASONS = {
    " -- arguments fixed by the convention (A-1, A-4, #59)",
    # The stop-limit methods' six positional arguments also exceed PLR0917's limit.
    ", PLR0917 -- arguments fixed by the convention (A-1, A-4, #59)",
    " -- one argument per order body field",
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


def test_the_scan_reads_every_stage_module():
    assert {path.stem for path in MODULES} >= {"__init__", *STAGE_NAMES}


# The stage names, importable from the sub-package


@pytest.mark.parametrize(
    ("module", "name"),
    [(module, name) for module, names in STAGE_NAMES.items() for name in names],
)
def test_each_stage_name_is_imported_from_the_sub_package_as_its_module_defines_it(
    module: str, name: str
):
    defining = importlib.import_module(f"{PACKAGE}.{module}")

    assert getattr(_placement, name) is getattr(defining, name)
    assert name in defined_names(Path(defining.__file__ or ""))


def test_the_sub_package_exports_nothing_and_adds_no_client_section():
    assert _placement.__all__ == []
    assert _placement.CLIENT_DOC == ""


# Source rules


def catching_functions(path: Path) -> list[str]:
    """The name of each top-level function holding a ``try``, once per ``try``."""
    return [
        function.name
        for function in tree(path).body
        if isinstance(function, ast.FunctionDef)
        for node in ast.walk(function)
        if isinstance(node, ast.Try | ast.TryStar)
    ]


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_no_module_catches_an_exception_or_logs(path: Path):
    tries = [node for node in ast.walk(tree(path)) if isinstance(node, ast.Try | ast.TryStar)]
    # The send step raises an unreadable reply again as a request failure.
    allowed = ["send_option_order"] if path.name == "pipeline.py" else []

    assert catching_functions(path) == allowed
    assert len(tries) == len(allowed)
    for handler in (handler for node in tries for handler in node.handlers):
        assert isinstance(handler.body[-1], ast.Raise)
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
def test_no_module_rounds_with_round_price(path: Path):
    nodes = list(ast.walk(tree(path)))
    names = {node.id for node in nodes if isinstance(node, ast.Name)}
    attributes = {node.attr for node in nodes if isinstance(node, ast.Attribute)}
    aliases = {
        alias.name for node in nodes if isinstance(node, ast.ImportFrom) for alias in node.names
    }

    assert "round_price" not in names | attributes | aliases


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_only_the_pipeline_yields(path: Path):
    yields = [node for node in ast.walk(tree(path)) if isinstance(node, ast.Yield | ast.YieldFrom)]

    assert bool(yields) is (path.name == "pipeline.py")


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_no_size_noqa_but_plr0913_with_its_reason(path: Path):
    source = path.read_text(encoding="utf-8")

    assert not SIZE_NOQA.search(source)
    for found in PLR0913_NOQA.finditer(source):
        assert found["reason"] in PLR0913_REASONS, found[0]


@pytest.mark.parametrize("path", MODULES, ids=lambda path: path.name)
def test_no_module_level_name_is_a_removed_name(path: Path):
    assert defined_names(path) & REMOVED_NAMES == set()
