"""The banking slot composed from ``_transfers`` and the other banking sub-packages.

These cases pin the composition, the shared records' exports and the paged read's home only. The other
sub-packages (``_internal_transfers``, ``_bank_reads``, which also adds ``BankAccount``'s
fields, and ``_activity``) add members, exports and docstring sections, which keep every case
here true.
"""

import ast
from pathlib import Path
from types import ModuleType
from typing import cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import _banking
from greenrobin_stocks._banking import (
    _activity,
    _bank_reads,
    _bank_records,
    _internal_transfers,
    _paged_read,
    _transfers,
)
from greenrobin_stocks._banking._bank_reads import reads
from greenrobin_stocks._banking._internal_transfers import routine
from greenrobin_stocks._banking._transfers import routines
from greenrobin_stocks._core import AsyncCore, SyncCore, new_sync_state
from greenrobin_stocks._core.seam import _members
from tests.client.test_core_imports import imported
from tests.client.test_seam import is_slot_import_forbidden

pytestmark = pytest.mark.unit

SLOT = "greenrobin_stocks._banking"
SLOT_DIR = Path(_banking.__file__).parent
SUBPACKAGES = (_transfers, _internal_transfers, _bank_reads, _activity)
PARTS = (_bank_records, *SUBPACKAGES)
EXPORTS = ("BankAccount", "BankTransfer")
CHECKS = ("check_bank_id", "check_relationship_url", "check_amount", "refuse_ira")


def modules_of(part: ModuleType) -> list[Path]:
    """The source files of one part: its module, or every module of its sub-package."""
    path = Path(cast("str", part.__file__))
    return sorted(path.parent.rglob("*.py")) if path.name == "__init__.py" else [path]


def slot_imports(part: ModuleType) -> set[str]:
    """Every module of the slot that one part imports."""
    return {
        name
        for path in modules_of(part)
        for name in imported(path)
        if name == SLOT or name.startswith(f"{SLOT}.")
    }


# Composition


def test_the_mixins_derive_from_the_sub_packages_in_order():
    assert _banking.SyncMethods.__bases__ == tuple(sub.SyncMethods for sub in SUBPACKAGES)
    assert _banking.AsyncMethods.__bases__ == tuple(sub.AsyncMethods for sub in SUBPACKAGES)


def test_the_composite_mixins_define_no_member_of_their_own():
    assert _members(_banking.SyncMethods) == set()
    assert _members(_banking.AsyncMethods) == set()


def test_the_slot_exports_merge_the_parts_in_order():
    assert _banking.__all__ == [name for part in PARTS for name in part.__all__]


def test_the_docstring_section_joins_the_sub_packages_non_empty_sections():
    sections = (sub.CLIENT_DOC for sub in SUBPACKAGES)
    assert "\n\n".join(doc for doc in sections if doc) == _banking.CLIENT_DOC


def test_the_construction_hook_registers_nothing():
    state = new_sync_state(None)
    try:
        assert _banking.construct(state) is None
        assert state._slots == {}
    finally:
        cast("httpx2.Client", state.http).close()


@pytest.mark.parametrize(
    "sub", [_internal_transfers, _bank_reads, _activity], ids=lambda m: m.__name__
)
def test_the_other_sub_packages_are_on_the_core_bases(sub: ModuleType):
    assert sub.SyncMethods.__bases__ == (SyncCore,)
    assert sub.AsyncMethods.__bases__ == (AsyncCore,)
    assert isinstance(sub.CLIENT_DOC, str)
    assert sub.__doc__
    assert not hasattr(sub, "construct")


# Exports


def test_bank_records_exports_the_two_models():
    assert _bank_records.__all__ == list(EXPORTS)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_model_is_exported_from_the_slot_and_the_package(name: str):
    assert name in _banking.__all__
    assert name in greenrobin_stocks.__all__
    assert getattr(greenrobin_stocks, name) is getattr(_bank_records, name)


def test_the_slot_exports_no_exception_class():
    exported = [getattr(_banking, name) for name in _banking.__all__]
    assert [cls for cls in exported if issubclass(cls, BaseException)] == []


@pytest.mark.parametrize("name", CHECKS)
def test_the_checks_are_package_private(name: str):
    assert callable(getattr(_bank_records, name))
    for namespace in (*PARTS, _banking, greenrobin_stocks):
        assert name not in namespace.__all__
    assert not hasattr(greenrobin_stocks, name)


def test_the_transfers_check_the_amount_with_the_shared_check():
    assert routines.check_amount is _bank_records.check_amount
    assert not hasattr(routines, "MAX_PLACES")


def test_both_transfer_routines_refuse_an_ira_with_the_shared_check():
    assert routines.refuse_ira is _bank_records.refuse_ira
    assert routine.refuse_ira is _bank_records.refuse_ira


# Import direction


def slot_files() -> list[Path]:
    return sorted(SLOT_DIR.rglob("*.py"))


@pytest.mark.parametrize("path", slot_files(), ids=lambda p: str(p.relative_to(SLOT_DIR)))
def test_no_module_imports_the_clients_the_root_or_a_public_module(path: Path):
    assert [name for name in imported(path) if is_slot_import_forbidden(name)] == []


@pytest.mark.parametrize("part", [*PARTS, _paged_read], ids=lambda m: m.__name__)
def test_no_part_imports_the_slot_itself(part: ModuleType):
    assert SLOT not in slot_imports(part)


@pytest.mark.parametrize("part", [_transfers, _bank_records, _paged_read], ids=lambda m: m.__name__)
def test_transfers_and_the_shared_modules_import_no_other_sub_package(part: ModuleType):
    others = [sub.__name__ for sub in SUBPACKAGES if sub is not part]
    assert [
        name
        for name in slot_imports(part)
        if any(name == o or name.startswith(f"{o}.") for o in others)
    ] == []


@pytest.mark.parametrize(
    "sub", [_internal_transfers, _bank_reads, _activity], ids=lambda m: m.__name__
)
def test_the_other_sub_packages_import_no_sibling_sub_package(sub: ModuleType):
    siblings = [other.__name__ for other in SUBPACKAGES if other is not sub]
    assert [
        name
        for name in slot_imports(sub)
        if any(name == s or name.startswith(f"{s}.") for s in siblings)
    ] == []


# The paged read


def defines_read_records(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return any(
        isinstance(node, ast.FunctionDef) and node.name == "read_records" for node in tree.body
    )


def test_the_paged_read_is_defined_in_its_own_module_only():
    defining = [path.relative_to(SLOT_DIR) for path in slot_files() if defines_read_records(path)]

    assert defining == [Path("_paged_read.py")]
    assert _paged_read.read_records.__module__ == _paged_read.__name__
    assert not hasattr(_bank_records, "read_records")
    assert _activity.read_records is _paged_read.read_records
    assert reads.read_records is _paged_read.read_records
    for namespace in (*PARTS, _banking, greenrobin_stocks):
        assert "read_records" not in namespace.__all__
    assert not hasattr(greenrobin_stocks, "read_records")
