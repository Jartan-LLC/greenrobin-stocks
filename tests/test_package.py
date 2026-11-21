"""The package and every module in it import, report the installed version, and bring httpx2's
WebSocket support."""

import importlib
import importlib.metadata
import pkgutil

import pytest

# pytest, the test runner, requires packaging.
from packaging.requirements import Requirement
from packaging.version import Version

import greenrobin_stocks

pytestmark = pytest.mark.unit

MODULES = sorted(m.name for m in pkgutil.iter_modules(greenrobin_stocks.__path__))


def test_version_matches_the_installed_distribution():
    assert greenrobin_stocks.__version__ == importlib.metadata.version("greenrobin-stocks")


def test_httpx2_is_required_with_its_websocket_extra():
    requires = importlib.metadata.requires("greenrobin-stocks") or []
    httpx2 = [r for r in map(Requirement, requires) if r.name == "httpx2"]

    assert [(sorted(r.extras), str(r.specifier), r.marker) for r in httpx2] == [
        (["ws"], ">=2.16.2", None)
    ]
    importlib.import_module("wsproto")
    assert Version(importlib.metadata.version("wsproto")) >= Version("1.2")


SLOTS = [
    "_request",
    "_models",
    "_sessions",
    "_market_data",
    "_accounts",
    "_banking",
    "_options",
    "_stock_orders",
    "_option_orders",
    "_crypto",
    "_documents",
    "_futures",
    "_streaming",
    "_crypto_trading_api",
    "_ipo",
]


def test_modules_are_found():
    assert [name for name in ["_core", "_clients", *SLOTS] if name not in MODULES] == []


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name: str):
    importlib.import_module(f"greenrobin_stocks.{name}")
