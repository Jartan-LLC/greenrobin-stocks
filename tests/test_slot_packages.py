"""Every package that defines client methods is composed into the clients, and no other is."""

import importlib
import inspect
import pkgutil

import pytest

import greenrobin_stocks
from greenrobin_stocks import _clients
from greenrobin_stocks._core import SyncCore

pytestmark = pytest.mark.unit


def _binds_sync_methods(name: str) -> bool:
    methods = getattr(importlib.import_module(name), "SyncMethods", None)
    return inspect.isclass(methods) and issubclass(methods, SyncCore)


def test_the_packages_binding_sync_methods_are_exactly_the_slots():
    # GIVEN the package's top-level packages, each a directory with an __init__.py
    packages = [
        f"{greenrobin_stocks.__name__}.{module.name}"
        for module in pkgutil.iter_modules(greenrobin_stocks.__path__)
        if module.ispkg
    ]

    # WHEN those whose module binds a SyncMethods class deriving from SyncCore are kept
    with_methods = sorted(name for name in packages if _binds_sync_methods(name))

    # THEN they are the clients' slots, no more and no fewer
    assert with_methods == sorted(slot.__name__ for slot in _clients.SLOTS)
