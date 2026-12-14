"""A fresh execution of the clients module, for the tests of its completed docstrings."""

import importlib.util
from types import ModuleType


def fresh_clients_module() -> ModuleType:
    """Execute ``_clients.py`` again, outside ``sys.modules``, so its docstrings re-complete."""
    spec = importlib.util.find_spec("greenrobin_stocks._clients")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
