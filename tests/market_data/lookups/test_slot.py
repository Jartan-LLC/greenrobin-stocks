"""The market-data slot composed from ``_lookups``, ``_company`` and ``_markets``."""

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
from greenrobin_stocks._market_data import _company, _lookups, _markets
from greenrobin_stocks._request import errors
from tests.client.test_core_imports import imported
from tests.client.test_seam import is_slot_import_forbidden

pytestmark = pytest.mark.unit

SUBPACKAGES = (_lookups, _company, _markets)
SLOT_DIR = Path(_market_data.__file__).parent
# The package-private names the slot root re-imports from _lookups for other areas.
PRIVATE_NAMES = (
    "NotFound",
    "InstrumentRef",
    "Symbols",
    "normalize_symbols",
    "normalize_symbol",
    "check_instrument_url",
    "check_instrument_id",
    "assemble",
    "MismatchError",
    "instrument_for_symbol",
    "instrument_id_for_symbol",
    "instruments_for_urls",
    "instruments_for_ids",
    "read_by_symbols",
    "instrument_refs_for_symbols",
    "quotes_for_symbols",
    "quote_for_symbol",
    "quotes_for_ids",
    "latest_price_for_symbol",
    "select_price",
    "symbol_by_url",
)
# The ``_company`` names other areas import from the slot root.
COMPANY_NAMES = ("Fundamentals", "fundamentals_for_refs")
EXPORTS = (
    "StockInstrument",
    "StockQuote",
    "Pricebook",
    "PricebookLevel",
    "PricebookPrice",
    "UnknownSymbol",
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


@pytest.mark.parametrize("name", PRIVATE_NAMES)
def test_each_private_name_is_one_object_on_both_import_paths_and_never_exported(name: str):
    assert getattr(_market_data, name) is getattr(_lookups, name)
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
    # The request path defines and exports it; the slot re-imports it for its importers.
    defined = errors.IncompleteResponseError
    assert greenrobin_stocks.IncompleteResponseError is defined
    assert _request.IncompleteResponseError is defined
    assert _market_data.IncompleteResponseError is defined
    assert _lookups.IncompleteResponseError is defined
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
def test_no_module_imports_the_clients_the_root_or_interim_code(path: Path):
    assert [name for name in imported(path) if is_slot_import_forbidden(name)] == []


@pytest.mark.parametrize("sub", ["_company", "_markets"])
def test_company_and_markets_never_import_the_slot_itself(sub: str):
    for path in (SLOT_DIR / sub).rglob("*.py"):
        names = list(imported(path))
        assert "greenrobin_stocks._market_data" not in names
        assert not any(
            name.startswith("greenrobin_stocks._market_data.")
            and not name.startswith("greenrobin_stocks._market_data._lookups")
            and not name.startswith(f"greenrobin_stocks._market_data.{sub}")
            for name in names
        )
