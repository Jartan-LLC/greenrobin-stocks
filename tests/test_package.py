"""The package and every module in it import, and report the installed version."""

import importlib
import importlib.metadata
import pkgutil

import pytest

import greenrobin_stocks

pytestmark = pytest.mark.unit

MODULES = sorted(m.name for m in pkgutil.iter_modules(greenrobin_stocks.__path__))


def test_version_matches_the_installed_distribution():
    assert greenrobin_stocks.__version__ == importlib.metadata.version("greenrobin-stocks")


def test_modules_are_found():
    assert "authentication" in MODULES


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name: str):
    importlib.import_module(f"greenrobin_stocks.{name}")
