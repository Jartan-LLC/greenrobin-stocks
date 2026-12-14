"""The accounts slot composed from ``_selection``, ``_records``, ``_holdings`` and ``_history``.

Covers the composition, the two import paths of the selection and the clash checks inside
the slot and across every slot.
"""

import subprocess
import sys
import textwrap
from pathlib import Path
from typing import cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _accounts
from greenrobin_stocks._accounts import _history, _holdings, _records, _selection
from greenrobin_stocks._core import AsyncCore, SyncCore, check_members, new_sync_state
from tests.client.imports_support import imported, is_slot_import_forbidden

pytestmark = pytest.mark.unit

SUBPACKAGES = (_selection, _records, _holdings, _history)
SLOT_DIR = Path(_accounts.__file__).parent
PRIVATE_NAMES = (
    "ACCOUNT_NOUNS",
    "AccountsAsked",
    "account_of_read",
    "account_url_number",
    "asked_account_number",
    "check_account_number",
    "checked_account_numbers",
    "default_entry",
    "entry_number",
    "list_account_entries",
    "listed_entries",
    "read_accounts_asked",
    "resolve_account",
)
EXPORTS = [
    "Account",
    "AccountCashBalance",
    "AccountMarginBalance",
    "Portfolio",
    "DefaultAccountError",
    "MultipleProductAccountsError",
]


# The slot's shape


def test_the_mixins_derive_from_the_four_sub_packages_in_order():
    assert _accounts.SyncMethods.__bases__ == tuple(sub.SyncMethods for sub in SUBPACKAGES)
    assert _accounts.AsyncMethods.__bases__ == tuple(sub.AsyncMethods for sub in SUBPACKAGES)


def test_the_slot_exports_merge_the_sub_packages_in_order():
    assert _accounts.__all__ == [name for sub in SUBPACKAGES for name in sub.__all__]
    assert _selection.__all__ == EXPORTS


def test_the_construction_hook_and_the_docstring_section_are_empty():
    state = new_sync_state(None)
    try:
        assert _accounts.construct(state) is None
        assert state._slots == {}
    finally:
        cast("httpx2.Client", state.http).close()
    assert _accounts.CLIENT_DOC == ""
    assert _selection.CLIENT_DOC == ""


@pytest.mark.parametrize("name", PRIVATE_NAMES)
def test_each_private_name_is_one_object_on_both_import_paths_and_never_exported(name: str):
    assert getattr(_accounts, name) is getattr(_selection, name)
    for namespace in (_accounts, *SUBPACKAGES, greenrobin_stocks):
        assert name not in namespace.__all__


# Imports: the seam's slot import rule, and no sub-package imports the slot


def slot_modules() -> list[Path]:
    return sorted(SLOT_DIR.rglob("*.py"))


@pytest.mark.parametrize("path", slot_modules(), ids=lambda p: str(p.relative_to(SLOT_DIR)))
def test_no_module_imports_the_clients_the_root_or_a_public_module(path: Path):
    assert [name for name in imported(path) if is_slot_import_forbidden(name)] == []


@pytest.mark.parametrize(
    "path",
    [path for path in slot_modules() if path.parent != SLOT_DIR],
    ids=lambda p: str(p.relative_to(SLOT_DIR)),
)
def test_no_sub_package_module_imports_the_slot_itself(path: Path):
    assert "greenrobin_stocks._accounts" not in list(imported(path))


@pytest.mark.parametrize("path", sorted((SLOT_DIR / "_selection").rglob("*.py")), ids=str)
def test_selection_imports_no_sibling_sub_package(path: Path):
    for name in imported(path):
        assert not name.startswith(
            (
                "greenrobin_stocks._accounts._records",
                "greenrobin_stocks._accounts._holdings",
                "greenrobin_stocks._accounts._history",
            )
        )


# Inside the slot: a clash between two sub-packages, or two records topics, fails the import
# naming it

RECORDS = "greenrobin_stocks._accounts._records"
TAMPER = """
import importlib.abc
import importlib.machinery
import sys


class Tamper(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name != TARGET:
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        run = spec.loader.exec_module

        def exec_module(module):
            run(module)
            tamper(module)

        spec.loader.exec_module = exec_module
        return spec


sys.meta_path.insert(0, Tamper())
"""


def import_with(tamper: str, target: str = RECORDS) -> subprocess.CompletedProcess[str]:
    """Import the package in a child interpreter after ``tamper`` edits module ``target``."""
    script = (
        f"TARGET = {target!r}\n" + TAMPER + textwrap.dedent(tamper) + "\nimport greenrobin_stocks\n"
    )
    return subprocess.run(  # noqa: S603 -- this interpreter, isolated, on a fixed script
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, check=False
    )


def assert_failed_naming(result: subprocess.CompletedProcess[str], *parts: str) -> None:
    """Assert the child's import failed with a ``TypeError`` whose report holds each part."""
    assert result.returncode != 0
    for part in ("TypeError", *parts):
        assert part in result.stderr, part


def test_a_method_two_sub_packages_define_fails_the_import_naming_it_and_both_owners():
    result = import_with(
        """
        def tamper(module):
            module.user_profiles.SyncMethods.get_all_accounts = lambda self: None
        """
    )

    assert_failed_naming(
        result,
        "greenrobin_stocks._accounts.SyncMethods: 'get_all_accounts' is defined by both "
        "greenrobin_stocks._accounts._selection.methods.SyncMethods and "
        "greenrobin_stocks._accounts._records.user_profiles.SyncMethods",
    )


def test_a_method_two_records_topics_define_fails_the_import_naming_it_and_both_owners():
    result = import_with(
        """
        def tamper(module):
            module.SyncMethods.load_user_profile = lambda self: None
        """,
        target=f"{RECORDS}.positions",
    )

    assert_failed_naming(
        result,
        "greenrobin_stocks._accounts._records.SyncMethods:",
        "'load_user_profile'",
        "greenrobin_stocks._accounts._records.user_profiles.SyncMethods",
        "greenrobin_stocks._accounts._records.positions.SyncMethods",
    )


def test_a_class_two_sub_packages_export_fails_the_import_naming_it():
    result = import_with(
        """
        def tamper(module):
            module.Account = type("Account", (), {})
            module.__all__ = ["Account"]
        """
    )

    assert_failed_naming(
        result,
        "'Account'",
        "greenrobin_stocks._accounts._selection",
        "greenrobin_stocks._accounts._records",
    )


def test_the_untampered_child_import_succeeds():
    result = import_with(
        """
        def tamper(module):
            pass
        """
    )

    assert result.returncode == 0, result.stderr


# Across every slot: each slot mixin expanded to its MRO classes below the core base


def expanded(client: type, core: type) -> list[type]:
    return [cls for cls in client.__mro__[1:] if cls not in core.__mro__]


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
    mixins = expanded(client, core)

    assert set(subs) <= set(mixins)
    check_members(client, core, mixins)


class SampleSub(SyncCore):
    """A sample sub-package mixin redefining a ``_selection`` method."""

    def get_all_accounts(self) -> None: ...


class SampleSlot(SampleSub):
    """A sample sub-packaged slot's composed mixin: no member of its own."""


def test_a_sample_sub_packaged_slots_clash_fails_only_when_expanded():
    mixins = expanded(Client, SyncCore)

    with pytest.raises(TypeError) as raised:
        check_members(Client, SyncCore, [*mixins, SampleSlot, SampleSub])

    message = str(raised.value)
    assert "'get_all_accounts'" in message
    assert "greenrobin_stocks._accounts._selection.methods.SyncMethods" in message
    assert f"{__name__}.SampleSub" in message
    check_members(Client, SyncCore, [*mixins, SampleSlot])
