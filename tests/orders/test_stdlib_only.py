"""The shared argument checks import only the standard library, so any area imports them freely."""

import sys
from pathlib import Path
from types import ModuleType

import pytest

from greenrobin_stocks._orders import choices, ids, increments
from tests.client.imports_support import imported

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("module", [choices, ids, increments], ids=lambda module: module.__name__)
def test_the_module_imports_only_the_standard_library(module: ModuleType) -> None:
    assert module.__file__ is not None
    modules = set(imported(Path(module.__file__)))

    assert modules
    assert {name for name in modules if name.split(".")[0] not in sys.stdlib_module_names} == set()
