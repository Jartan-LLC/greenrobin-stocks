"""The ``_quotes`` sub-package: its exports, its package-private names and its imports.

Each check asserts this sub-package's own names, by subset, never a full list other code
extends.
"""

from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _options
from greenrobin_stocks._options import _quotes
from greenrobin_stocks._options._quotes import batch
from tests.client.test_core_imports import imported
from tests.client.test_seam import is_slot_import_forbidden

pytestmark = pytest.mark.unit

QUOTES_DIR = Path(_quotes.__file__).parent
EXPORTS = ("OptionQuote", "QuotedOption", "ProfitabilityKeywords")
PACKAGE_PRIVATE = ("quotes_for_options", "MARKET_DATA_BATCH")
QUOTES_MODULES = sorted(QUOTES_DIR.glob("*.py"))


def test_the_exports_are_listed_in_order():
    positions = [_quotes.__all__.index(name) for name in EXPORTS]

    assert positions == sorted(positions)
    assert set(EXPORTS) <= set(greenrobin_stocks.__all__)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_is_the_sub_packages_class(name: str):
    assert getattr(greenrobin_stocks, name) is getattr(_quotes, name)


@pytest.mark.parametrize("name", PACKAGE_PRIVATE)
def test_the_batched_routine_and_its_limit_are_package_private(name: str):
    assert hasattr(_quotes, name)
    for namespace in (_quotes, _options, greenrobin_stocks):
        assert name not in namespace.__all__


def test_the_limit_and_the_endpoint():
    # Pinned on purpose: 17 is what pyhood reports Robinhood accepting, unconfirmed against
    # Robinhood, so a change to it should be a deliberate one.
    assert _quotes.MARKET_DATA_BATCH == 17
    assert batch.OPTION_MARKET_DATA == "https://api.robinhood.com/marketdata/options/"


@pytest.mark.parametrize(
    ("client", "mixin"),
    [(Client, _quotes.SyncMethods), (AsyncClient, _quotes.AsyncMethods)],
    ids=["Client", "AsyncClient"],
)
def test_the_mixins_are_in_the_clients(client: type, mixin: type):
    assert mixin in client.__mro__


@pytest.mark.parametrize("path", QUOTES_MODULES, ids=lambda p: p.name)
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
        and not name.startswith("greenrobin_stocks._options._quotes.")
    ] == []
