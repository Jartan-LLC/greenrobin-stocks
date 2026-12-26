"""The shared argument checks import only the standard library, so any area imports them freely.

``increments`` also imports ``_core`` for its bug clause: ``_core`` imports no other slot
(``tests/client/test_core_imports.py``), so that import opens no cycle.
"""

import sys
from pathlib import Path
from types import ModuleType

import pytest

from greenrobin_stocks._orders import choices, ids, increments
from tests.client.imports_support import imported

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("module", "allowed"),
    [
        pytest.param(choices, set[str](), id="choices"),
        pytest.param(ids, set[str](), id="ids"),
        pytest.param(increments, {"greenrobin_stocks._core"}, id="increments"),
    ],
)
def test_the_module_imports_only_the_standard_library(
    module: ModuleType, allowed: set[str]
) -> None:
    assert module.__file__ is not None
    modules = set(imported(Path(module.__file__)))

    assert modules
    assert {
        name for name in modules if name.split(".")[0] not in sys.stdlib_module_names
    } == allowed
