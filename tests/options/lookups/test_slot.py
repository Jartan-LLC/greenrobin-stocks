"""The options slot composed from ``_lookups``, ``_quotes`` and ``_positions`` (LD-1, LD-2)."""

from pathlib import Path
from types import ModuleType
from typing import cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _options
from greenrobin_stocks._core import (
    AsyncCore,
    SyncCore,
    check_exports,
    check_members,
    new_sync_state,
)
from greenrobin_stocks._options import _lookups, _positions, _quotes
from tests.client.test_core_imports import imported
from tests.client.test_seam import is_slot_import_forbidden

pytestmark = pytest.mark.unit

SUBPACKAGES = (_lookups, _quotes, _positions)
SLOT_DIR = Path(_options.__file__).parent
LOOKUPS_DIR = SLOT_DIR / "_lookups"
EXPORTS = (
    "OptionChain",
    "OptionChainUnderlying",
    "OptionTickSchedule",
    "OptionInstrument",
    "NoTradableChainError",
    "OptionNotFoundError",
    "AmbiguousOptionError",
)
# The I-009-001 operations, re-imported by the slot for other slots.
OPERATIONS = (
    "chain_for_symbol",
    "chain_id_for_symbol",
    "tradable_options",
    "option_for_contract",
    "option_id_for_contract",
    "option_for_id",
)
# The vocabulary, importable from _lookups only.
VOCABULARY = (
    "OptionFilters",
    "check_filters",
    "check_contract",
    "read_date",
    "ChainRef",
    "resolve_chains",
    "pick_chain",
    "search_options",
    "matches",
    "OPTION_INSTRUMENTS",
    "OPTION_CHAINS",
    "option_instrument_url",
)


# The slot's shape


def test_the_mixins_derive_from_the_three_sub_packages_in_order():
    assert _options.SyncMethods.__bases__ == (
        _lookups.SyncMethods,
        _quotes.SyncMethods,
        _positions.SyncMethods,
    )
    assert _options.AsyncMethods.__bases__ == (
        _lookups.AsyncMethods,
        _quotes.AsyncMethods,
        _positions.AsyncMethods,
    )


def test_the_slot_exports_merge_the_sub_packages_in_order():
    assert _options.__all__ == _lookups.__all__ + _quotes.__all__ + _positions.__all__
    own = [name for name in _lookups.__all__ if name in EXPORTS]
    assert own == list(EXPORTS)


def test_the_construction_hook_registers_nothing():
    state = new_sync_state(None)
    try:
        assert _options.construct(state) is None
        assert state._slots == {}
    finally:
        cast("httpx2.Client", state.http).close()
    assert _options.CLIENT_DOC == ""


@pytest.mark.parametrize(
    ("sub", "owner"),
    [(_quotes, "Scope 2"), (_positions, "Scope 3")],
    ids=["_quotes", "_positions"],
)
def test_quotes_and_positions_have_the_slot_shape_and_name_their_owner(sub: ModuleType, owner: str):
    assert issubclass(sub.SyncMethods, SyncCore)
    assert issubclass(sub.AsyncMethods, AsyncCore)
    assert isinstance(sub.__all__, list)
    assert owner in (sub.__doc__ or "")


@pytest.mark.parametrize("name", OPERATIONS)
def test_each_operation_is_one_object_on_both_import_paths_and_never_exported(name: str):
    assert getattr(_options, name) is getattr(_lookups, name)
    for namespace in (_options, *SUBPACKAGES, greenrobin_stocks):
        assert name not in namespace.__all__


@pytest.mark.parametrize("name", VOCABULARY)
def test_each_vocabulary_name_is_importable_from_lookups_only(name: str):
    assert hasattr(_lookups, name)
    assert not hasattr(_options, name)
    for namespace in (_options, *SUBPACKAGES, greenrobin_stocks):
        assert name not in namespace.__all__


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_resolves_from_the_package(name: str):
    assert name in greenrobin_stocks.__all__
    assert getattr(greenrobin_stocks, name) is getattr(_lookups, name)


# LD-1: clashes between sub-packages, refused by name and owners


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
        ("greenrobin_stocks._options._lookups", {"SampleExport": SampleExport}, ["SampleExport"]),
        ("greenrobin_stocks._options._quotes", {"SampleExport": SampleExport}, ["SampleExport"]),
    ]
    with pytest.raises(TypeError, match="'SampleExport' is exported twice") as raised:
        check_exports(groups)
    assert "_lookups" in str(raised.value)
    assert "_quotes" in str(raised.value)


# LD-1: the cross-slot check over the shipped clients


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


# Imports (seam slot-import rule, the constraints of the architecture)


def slot_modules() -> list[Path]:
    return [SLOT_DIR / "__init__.py", *sorted(LOOKUPS_DIR.glob("*.py"))]


@pytest.mark.parametrize("path", slot_modules(), ids=lambda p: str(p.relative_to(SLOT_DIR)))
def test_no_module_imports_the_clients_the_root_interim_code_or_logging(path: Path):
    names = list(imported(path))
    assert [name for name in names if is_slot_import_forbidden(name)] == []
    assert "logging" not in names
    assert [
        name
        for name in names
        if name.startswith("greenrobin_stocks._market_data")
        and name != "greenrobin_stocks._market_data"
    ] == []


@pytest.mark.parametrize("path", sorted(LOOKUPS_DIR.glob("*.py")), ids=lambda p: p.name)
def test_lookups_imports_neither_its_siblings_nor_the_slot(path: Path):
    for name in imported(path):
        assert name != "greenrobin_stocks._options"
        assert not name.startswith("greenrobin_stocks._options._quotes")
        assert not name.startswith("greenrobin_stocks._options._positions")
