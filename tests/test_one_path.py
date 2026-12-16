"""The package reaches Robinhood through ``Client`` and ``AsyncClient`` only.

No public submodule is left, no module holds a shared HTTP client or a login flag, importing
the package builds no client, no package file defines a function with a 3.4.16 name outside
the clients' own classes, and a 3.4.16 helper that was never exported raises Python's ordinary
errors. The submodule, state and name checks return their findings as sorted ``(where, name)``
pairs, and the import check the number of clients built: over the package each must find
nothing, and over a sample written to ``tmp_path`` exactly what was planted. The state check
reads each module's own attributes, so it misses a client held inside a dict, list or class;
the import check counts every client built while the package imports, wherever it is held.
The name check reads each file's module body and every class body in it, at any depth, and
names a method by its qualified name (``Class.name``); it skips function bodies, since a nested
function is no path a caller reaches, and the methods of the classes composed into ``Client``
and ``AsyncClient``, which are the one path. The removed package-level names are read from
``REMOVED_NAMES``; the helpers 3.4.16 never exported are ``HELPER_NAMES``, held here only.
``tests/client/test_removed_names.py`` checks the error each removed package-level name raises.
"""

import ast
import importlib
import importlib.util
import pkgutil
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import REMOVED_NAMES, RemovedNameError
from greenrobin_stocks._core.seam import defined_in

pytestmark = pytest.mark.unit

PACKAGE_DIR = Path(greenrobin_stocks.__file__).parent

# Every public module the package held before 4.0.0, 3.4.16's included; importing one must fail.
FORMER_MODULES = (
    "account",
    "authentication",
    "banking",
    "crypto",
    "documents",
    "export",
    "globals",
    "helper",
    "markets",
    "option_orders",
    "options",
    "orders",
    "profiles",
    "request",
    "sessions",
    "stocks",
    "urls",
)

# The helpers 3.4.16 defined at module level but never exported, so REMOVED_NAMES doesn't
# carry them.
HELPER_NAMES = frozenset(
    {
        "redact_url",
        "convert_none_to_string",
        "inputs_to_set",
        "error_argument_not_key_in_dictionary",
        "error_ticker_does_not_exist",
        "error_must_be_nonzero",
        "login_required",
        "set_login_state",
        "round_price",
    }
)


def import_package_modules(package: ModuleType) -> list[str]:
    prefix = f"{package.__name__}."
    names = [
        package.__name__,
        *(info.name for info in pkgutil.walk_packages(package.__path__, prefix)),
    ]
    for name in names:
        importlib.import_module(name)
    return names


def public_submodules(path: Path) -> list[tuple[str, str]]:
    """Top level only: a module inside a private package is private whatever its name (N-7)."""
    return sorted(
        (str(path), info.name)
        for info in pkgutil.iter_modules([str(path)])
        if not info.name.startswith("_")
    )


def state_findings(module: ModuleType) -> list[tuple[str, str]]:
    return sorted(
        (module.__name__, attribute)
        for attribute, value in vars(module).items()
        if isinstance(value, httpx2.Client | httpx2.AsyncClient)
        or (
            isinstance(value, bool)
            and ("LOGIN" in attribute.upper() or "LOGGED" in attribute.upper())
        )
    )


def composed_classes(*clients: type) -> dict[Path, frozenset[str]]:
    """The qualified names of the package's classes in each client's MRO, by defining file."""
    by_file: dict[Path, set[str]] = defaultdict(set)
    for client in clients:
        for cls in client.__mro__:
            module = defined_in(cls)
            if module.partition(".")[0] != greenrobin_stocks.__name__:
                continue
            file = sys.modules[module].__file__
            assert file is not None
            by_file[Path(file)].add(cls.__qualname__)
    return {path: frozenset(names) for path, names in by_file.items()}


def inventory_definitions(
    body: list[ast.stmt], owner: str, composed: frozenset[str]
) -> Iterator[str]:
    for node in body:
        if isinstance(node, ast.ClassDef):
            qualname = f"{owner}.{node.name}" if owner else node.name
            yield from inventory_definitions(node.body, qualname, composed)
        elif (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            # No inventory name starts with "_", so a private copy of one is never reported.
            and (node.name in REMOVED_NAMES or node.name in HELPER_NAMES)
            and owner not in composed
        ):
            yield f"{owner}.{node.name}" if owner else node.name


def inventory_findings(path: Path, composed: frozenset[str] = frozenset()) -> list[tuple[str, str]]:
    """Inventory-named definitions in ``path``, skipping the classes ``composed`` names."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return sorted({(str(path), name) for name in inventory_definitions(tree.body, "", composed)})


# Counts client constructions from before the first package import, so a client built at
# import anywhere in the walk is seen.
IMPORT_PROBE = """
import importlib, pkgutil, sys
import httpx2

built = 0

def counting(init):
    def wrapper(self, *args, **kwargs):
        global built
        built += 1
        init(self, *args, **kwargs)
    return wrapper

httpx2.Client.__init__ = counting(httpx2.Client.__init__)
httpx2.AsyncClient.__init__ = counting(httpx2.AsyncClient.__init__)
if len(sys.argv) > 2:
    sys.path.insert(0, sys.argv[2])
package = importlib.import_module(sys.argv[1])
for info in pkgutil.walk_packages(package.__path__, package.__name__ + "."):
    importlib.import_module(info.name)
print(built)
"""


def clients_built(package: str, path: Path | None = None) -> int:
    result = subprocess.run(  # noqa: S603 -- runs this interpreter on a fixed script
        [sys.executable, "-c", IMPORT_PROBE, package, *([str(path)] if path else [])],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return int(result.stdout)


def load_sample(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# No public submodule; each former module is gone


def test_the_package_has_no_public_submodule():
    assert public_submodules(PACKAGE_DIR) == []


@pytest.mark.parametrize("name", FORMER_MODULES)
def test_a_former_module_no_longer_imports(name: str):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(f"greenrobin_stocks.{name}")


def test_the_submodule_check_reports_a_public_module(tmp_path: Path):
    (tmp_path / "public.py").write_text("", encoding="utf-8")
    (tmp_path / "_private.py").write_text("", encoding="utf-8")

    assert public_submodules(tmp_path) == [(str(tmp_path), "public")]


# No module-level HTTP client or login flag in any package module


def test_no_package_module_holds_a_client_or_a_login_flag():
    findings = [
        finding
        for name in import_package_modules(greenrobin_stocks)
        for finding in state_findings(sys.modules[name])
    ]

    assert findings == []


def test_the_state_check_reports_a_client_and_a_login_flag(tmp_path: Path):
    sample = tmp_path / "holds_state.py"
    sample.write_text(
        "import httpx2\nCLIENT = httpx2.Client()\nLOGGED_IN = False\nREADY = True\n",
        encoding="utf-8",
    )
    module = load_sample(sample, "holds_state")
    try:
        findings = state_findings(module)
    finally:
        module.CLIENT.close()

    assert findings == [("holds_state", "CLIENT"), ("holds_state", "LOGGED_IN")]


# Importing the package builds no httpx2 client


def test_importing_the_package_builds_no_client():
    assert clients_built("greenrobin_stocks") == 0


def test_the_import_check_counts_a_client_built_at_import(tmp_path: Path):
    package = tmp_path / "sample_builds"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "builds.py").write_text(
        "import httpx2\nCLIENT = httpx2.Client()\n", encoding="utf-8"
    )

    assert clients_built("sample_builds", tmp_path) == 1


# No package file defines a function with a 3.4.16 name outside the clients' own classes


def package_inventory_findings(*, exclude_clients: bool) -> list[tuple[str, str]]:
    import_package_modules(greenrobin_stocks)
    composed = composed_classes(Client, AsyncClient) if exclude_clients else {}
    return [
        finding
        for path in sorted(PACKAGE_DIR.rglob("*.py"))
        for finding in inventory_findings(path, composed.get(path, frozenset()))
    ]


def test_no_package_file_defines_a_3_4_16_function_outside_the_clients():
    assert package_inventory_findings(exclude_clients=True) == []


def test_the_package_walk_reaches_the_clients_methods():
    """The exclusion is what empties the package check: without it the walk finds methods."""
    composed = composed_classes(Client, AsyncClient)

    findings = package_inventory_findings(exclude_clients=False)

    assert findings
    for path, name in findings:
        assert name.rpartition(".")[0] in composed[Path(path)], (path, name)


def test_the_name_check_reports_both_inventory_parts(tmp_path: Path):
    exported = min(REMOVED_NAMES)
    helper = min(HELPER_NAMES)
    sample = tmp_path / "defines_names.py"
    sample.write_text(
        f"def {exported}(): ...\nasync def {helper}(): ...\ndef _{helper}(): ...\n",
        encoding="utf-8",
    )

    assert inventory_findings(sample) == sorted([(str(sample), exported), (str(sample), helper)])


CLASS_SAMPLE = """
class Sample:
    def {exported}(self): ...

    class Inner:
        async def {helper}(self): ...
"""


def test_the_name_check_reports_a_class_method_and_a_nested_class_method(tmp_path: Path):
    exported = min(REMOVED_NAMES)
    helper = min(HELPER_NAMES)
    sample = tmp_path / "defines_methods.py"
    sample.write_text(CLASS_SAMPLE.format(exported=exported, helper=helper), encoding="utf-8")

    assert inventory_findings(sample) == sorted(
        [(str(sample), f"Sample.{exported}"), (str(sample), f"Sample.Inner.{helper}")]
    )


def test_the_name_check_skips_only_the_classes_named_as_composed(tmp_path: Path):
    exported = min(REMOVED_NAMES)
    helper = min(HELPER_NAMES)
    sample = tmp_path / "defines_methods.py"
    sample.write_text(CLASS_SAMPLE.format(exported=exported, helper=helper), encoding="utf-8")

    assert inventory_findings(sample, frozenset({"Sample", "Sample.Inner"})) == []
    assert inventory_findings(sample, frozenset({"Sample"})) == [
        (str(sample), f"Sample.Inner.{helper}")
    ]


def test_the_name_check_skips_a_nested_function(tmp_path: Path):
    exported = min(REMOVED_NAMES)
    helper = min(HELPER_NAMES)
    sample = tmp_path / "nests_functions.py"
    sample.write_text(
        f"def outer():\n    def {exported}(): ...\n\n"
        f"class Sample:\n    def method(self):\n        async def {helper}(): ...\n",
        encoding="utf-8",
    )

    assert inventory_findings(sample) == []


# A helper 3.4.16 never exported raises Python's ordinary errors


@pytest.mark.parametrize("name", sorted(HELPER_NAMES))
def test_an_unexported_helper_raises_the_ordinary_attribute_error(name: str):
    with pytest.raises(AttributeError) as raised:
        getattr(greenrobin_stocks, name)

    assert not isinstance(raised.value, RemovedNameError)
    assert "Client" not in str(raised.value)


@pytest.mark.parametrize("name", sorted(HELPER_NAMES))
def test_an_unexported_helper_raises_the_ordinary_import_error(name: str):
    with pytest.raises(ImportError) as raised:
        exec(f"from greenrobin_stocks import {name}", {})  # noqa: S102 -- the import statement is what is tested

    assert not isinstance(raised.value, RemovedNameError)
    assert "Client" not in str(raised.value)
