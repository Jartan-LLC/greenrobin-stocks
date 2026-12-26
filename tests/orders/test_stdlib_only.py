"""The shared argument checks import only the standard library, besides ``_core`` in ``increments``.

Why any area can still import them is in the ``greenrobin_stocks._orders`` package docstring.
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
def test_the_module_imports_only_the_standard_library_and_what_it_allows(
    module: ModuleType, allowed: set[str]
) -> None:
    assert module.__file__ is not None
    modules = set(imported(Path(module.__file__)))

    assert modules
    assert {
        name for name in modules if name.split(".")[0] not in sys.stdlib_module_names
    } == allowed
