"""The market-data slot composed from ``_lookups``, ``_company`` and ``_markets``."""

import ast
from pathlib import Path
from typing import cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _market_data, _request
from greenrobin_stocks._core import (
    AsyncCore,
    SyncCore,
    check_exports,
    check_members,
    new_sync_state,
)
from greenrobin_stocks._market_data import _company, _lookups, _markets, _shared
from greenrobin_stocks._request import errors
from tests.client.test_core_imports import imported, within
from tests.client.test_seam import is_slot_import_forbidden

pytestmark = pytest.mark.unit

SUBPACKAGES = (_lookups, _company, _markets)
SLOT_DIR = Path(_market_data.__file__).parent


def names_other_areas_import() -> tuple[str, ...]:
    names: set[str] = set()
    for path in Path(greenrobin_stocks.__file__).parent.rglob("*.py"):
        if path.is_relative_to(SLOT_DIR):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module == "greenrobin_stocks._market_data":
                names.update(alias.name for alias in node.names)
    return tuple(sorted(names - set(greenrobin_stocks.__all__) - {"*"}))


# The package-private names other areas import from the slot root, read from those importers
# rather than from the root's own imports, so a name the root stops providing fails here.
PRIVATE_NAMES = names_other_areas_import()
# The ``_company`` names other areas import from the slot root, the historicals alias, its
# intervals and check among them.
COMPANY_NAMES = (
    "Fundamentals",
    "fundamentals_for_refs",
    "Interval",
    "INTERVALS",
    "HistoricalsRule",
    "check_historicals_arguments",
)
EXPORTS = (
    "StockInstrument",
    "StockInstrumentTradability",
    "StockQuote",
    "Pricebook",
    "PricebookLevel",
    "PricebookPrice",
    "UnknownSymbol",
    "NoPrice",
    "UnknownSymbolError",
)


# The slot's shape


def test_the_mixins_derive_from_the_three_sub_packages_in_order():
    assert _market_data.SyncMethods.__bases__ == (
        _lookups.SyncMethods,
        _company.SyncMethods,
        _markets.SyncMethods,
    )
    assert _market_data.AsyncMethods.__bases__ == (
        _lookups.AsyncMethods,
        _company.AsyncMethods,
        _markets.AsyncMethods,
    )


def test_the_slot_exports_merge_the_sub_packages_in_order():
    assert _market_data.__all__ == _lookups.__all__ + _company.__all__ + _markets.__all__
    assert _lookups.__all__ == list(EXPORTS)


def test_the_construction_hook_registers_nothing():
    state = new_sync_state(None)
    try:
        assert _market_data.construct(state) is None
        assert state._slots == {}
    finally:
        cast("httpx2.Client", state.http).close()
    assert _market_data.CLIENT_DOC == ""


def test_the_private_names_hold_one_that_other_areas_import():
    assert "InstrumentRef" in PRIVATE_NAMES


@pytest.mark.parametrize("name", PRIVATE_NAMES)
def test_each_private_name_is_one_object_on_both_import_paths_and_never_exported(name: str):
    held = [getattr(sub, name) for sub in (*SUBPACKAGES, _shared) if hasattr(sub, name)]
    assert held
    assert all(obj is getattr(_market_data, name) for obj in held)
    for namespace in (_market_data, _lookups, _company, _markets, greenrobin_stocks):
        assert name not in namespace.__all__


@pytest.mark.parametrize("name", COMPANY_NAMES)
def test_each_company_name_other_areas_use_is_one_object_on_both_import_paths(name: str):
    assert getattr(_market_data, name) is getattr(_company, name)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_resolves_from_the_package(name: str):
    assert name in greenrobin_stocks.__all__
    assert getattr(greenrobin_stocks, name) is getattr(_lookups, name)


def test_incomplete_response_error_is_one_object_on_every_import_path():
    # The request path defines and exports it; the slot root re-imports it for its importers.
    defined = errors.IncompleteResponseError
    assert greenrobin_stocks.IncompleteResponseError is defined
    assert _request.IncompleteResponseError is defined
    assert _market_data.IncompleteResponseError is defined
    assert not hasattr(_lookups, "IncompleteResponseError")
    assert "IncompleteResponseError" in _request.__all__
    for namespace in (_market_data, _lookups, _company, _markets):
        assert "IncompleteResponseError" not in namespace.__all__


# Clashes between sub-packages, refused by name and owners


class SampleOne(SyncCore):
    def get_sample(self) -> None: ...

    def _helper(self) -> None: ...


class SampleTwo(SyncCore):
    def get_sample(self) -> None: ...


class SampleHelper(SyncCore):
    def _helper(self) -> None: ...


class SampleClose(SyncCore):
    def close(self) -> None: ...


class SampleSlot(SampleOne, SampleTwo):
    pass


OWNER = f"{__name__}."


@pytest.mark.parametrize(
    ("mixins", "name", "other"),
    [
        ((SampleOne, SampleTwo), "get_sample", "SampleTwo"),
        ((SampleHelper, SampleOne), "_helper", "SampleOne"),
        ((SampleClose,), "close", "SyncCore"),
    ],
    ids=["public", "private", "core-base"],
)
def test_a_member_two_parts_define_fails_naming_it_and_both_owners(
    mixins: tuple[type, ...], name: str, other: str
):
    with pytest.raises(TypeError) as raised:
        check_members(SampleSlot, SyncCore, list(mixins))
    message = str(raised.value)
    assert repr(name) in message
    assert other in message
    first = next(m for m in mixins if name in vars(m))
    assert f"{OWNER}{first.__qualname__}" in message


class SampleExport:
    pass


def test_a_class_two_sub_packages_export_fails_naming_it():
    groups = [
        (
            "greenrobin_stocks._market_data._lookups",
            {"SampleExport": SampleExport},
            ["SampleExport"],
        ),
        (
            "greenrobin_stocks._market_data._company",
            {"SampleExport": SampleExport},
            ["SampleExport"],
        ),
    ]
    with pytest.raises(TypeError, match="'SampleExport' is exported twice") as raised:
        check_exports(groups)
    assert "_lookups" in str(raised.value)
    assert "_company" in str(raised.value)


# The cross-slot check over the shipped clients


@pytest.mark.parametrize(
    ("client", "core", "subs"),
    [
        (Client, SyncCore, [sub.SyncMethods for sub in SUBPACKAGES]),
        (AsyncClient, AsyncCore, [sub.AsyncMethods for sub in SUBPACKAGES]),
    ],
    ids=["Client", "AsyncClient"],
)
def test_no_member_is_defined_twice_across_every_slot_and_sub_package(
    client: type, core: type, subs: list[type]
):
    mixins = [cls for cls in client.__mro__[1:] if cls not in core.__mro__]

    assert set(subs) <= set(mixins)
    check_members(client, core, mixins)


# Imports, under the slot import rule ``greenrobin_stocks._core.seam`` states


def slot_modules() -> list[Path]:
    return sorted(SLOT_DIR.rglob("*.py"))


@pytest.mark.parametrize("path", slot_modules(), ids=lambda p: str(p.relative_to(SLOT_DIR)))
def test_no_module_imports_the_clients_the_root_or_a_public_module(path: Path):
    assert [name for name in imported(path) if is_slot_import_forbidden(name)] == []


@pytest.mark.parametrize("sub", ["_company", "_markets"])
def test_company_and_markets_never_import_the_slot_itself(sub: str):
    for path in (SLOT_DIR / sub).rglob("*.py"):
        names = list(imported(path))
        assert "greenrobin_stocks._market_data" not in names
        assert not any(
            name.startswith("greenrobin_stocks._market_data.")
            and not name.startswith("greenrobin_stocks._market_data._lookups")
            and not name.startswith("greenrobin_stocks._market_data._shared")
            and not name.startswith(f"greenrobin_stocks._market_data.{sub}")
            for name in names
        )


# The shared layer below the three sub-packages

SHARED = "greenrobin_stocks._market_data._shared"
# The classes ``_lookups`` re-imports from the shared layer, for the slot's exports.
SHARED_NAMES = ("NoPrice", "UnknownSymbol", "UnknownSymbolError")


def names_imported_from(path: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            found.setdefault(node.module, set()).update(alias.name for alias in node.names)
    return found


def test_the_shared_layer_imports_no_sibling_package_and_suppresses_no_argument_limit():
    paths = sorted((SLOT_DIR / "_shared").rglob("*.py"))
    assert {path.name for path in paths} >= {
        "__init__.py",
        "assembly.py",
        "instrument_ref.py",
        "vocabulary.py",
    }
    siblings = [
        f"greenrobin_stocks._market_data.{sub}" for sub in ("_lookups", "_company", "_markets")
    ]
    for path in paths:
        names = list(imported(path))
        assert "greenrobin_stocks._market_data" not in names, path.name
        assert [name for name in names if any(within(name, sub) for sub in siblings)] == [], (
            path.name
        )
        assert "PLR0913" not in path.read_text(encoding="utf-8"), path.name


def test_company_reads_the_batched_read_and_instrument_ref_from_the_shared_layer():
    company = SLOT_DIR / "_company"
    assert {"read_by_symbols", "InstrumentRef"} <= names_imported_from(
        company / "fundamentals.py"
    ).get(SHARED, set())
    assert "read_by_symbols" in names_imported_from(company / "historicals.py").get(SHARED, set())
    for path in company.rglob("*.py"):
        for module, names in names_imported_from(path).items():
            if within(module, "greenrobin_stocks._market_data._lookups"):
                assert not names & {"read_by_symbols", "InstrumentRef"}, path.name


@pytest.mark.parametrize("name", SHARED_NAMES)
def test_each_shared_name_is_one_object_in_the_layer_and_lookups(name: str):
    assert getattr(_shared, name) is getattr(_lookups, name)
