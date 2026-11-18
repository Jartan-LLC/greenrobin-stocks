"""The package reaches Robinhood through ``Client`` and ``AsyncClient`` only.

No interim module is left, no module holds a shared HTTP client or a login flag, importing the
package builds no client, no package file defines a public top-level function with a 3.4.16
name, and every removed package-level name still points to ``Client`` and the migration guide.
Each check returns its findings as sorted ``(where, name)`` pairs: over the package it must find
nothing, and over a sample written to ``tmp_path`` exactly what was planted. Part (a) of the
3.4.16 inventory is read from ``REMOVED_NAMES``; part (b) is ``HELPER_NAMES``, held here only.
The file imports no deleted module.
"""

import ast
import importlib
import importlib.util
import pkgutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks._core import REMOVED_NAMES, RemovedNameError

pytestmark = pytest.mark.unit

PACKAGE_DIR = Path(greenrobin_stocks.__file__).parent

# The interim modules this removal deleted; importing one must fail.
INTERIM_MODULES = (
    "account",
    "authentication",
    "banking",
    "crypto",
    "documents",
    "export",
    "globals",
    "markets",
    "option_orders",
    "options",
    "orders",
    "profiles",
    "request",
    "sessions",
    "stocks",
)

# Part (b) of the 3.4.16 inventory: the helpers 3.4.16 defined at module level but never
# exported, so REMOVED_NAMES doesn't carry them.
HELPER_NAMES = frozenset(
    {
        "request_get",
        "request_post",
        "request_delete",
        "request_document",
        "filter_data",
        "redact_url",
        "convert_none_to_string",
        "inputs_to_set",
        "error_argument_not_key_in_dictionary",
        "error_ticker_does_not_exist",
        "error_must_be_nonzero",
        "login_required",
        "set_login_state",
        "update_session",
        "round_price",
    }
)


def package_modules(package: ModuleType) -> list[str]:
    prefix = f"{package.__name__}."
    names = [
        package.__name__,
        *(info.name for info in pkgutil.walk_packages(package.__path__, prefix)),
    ]
    for name in names:
        importlib.import_module(name)
    return names


def public_submodules(path: Path) -> list[tuple[str, str]]:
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


def inventory_findings(path: Path) -> list[tuple[str, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return sorted(
        {
            (str(path), node.name)
            for node in tree.body
            # No inventory name starts with "_", so a private copy of one is never reported.
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and (node.name in REMOVED_NAMES or node.name in HELPER_NAMES)
        }
    )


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
        check=True,
    )
    return int(result.stdout)


def load_sample(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# AC-003-1: no public submodule; each interim module is gone


def test_the_package_has_no_public_submodule():
    assert public_submodules(PACKAGE_DIR) == []


@pytest.mark.parametrize("name", INTERIM_MODULES)
def test_an_interim_module_no_longer_imports(name: str):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(f"greenrobin_stocks.{name}")


def test_the_submodule_check_reports_a_public_module(tmp_path: Path):
    (tmp_path / "public.py").write_text("", encoding="utf-8")
    (tmp_path / "_private.py").write_text("", encoding="utf-8")

    assert public_submodules(tmp_path) == [(str(tmp_path), "public")]


# AC-003-1b: no module-level HTTP client or login flag in any package module


def test_no_package_module_holds_a_client_or_a_login_flag():
    findings = [
        finding
        for name in package_modules(greenrobin_stocks)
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


# AC-003-2: importing the package builds no httpx2 client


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


# AC-003-6: no package file defines a public top-level function with a 3.4.16 name


def test_no_package_file_defines_a_3_4_16_function():
    findings = [
        finding
        for path in sorted(PACKAGE_DIR.rglob("*.py"))
        for finding in inventory_findings(path)
    ]

    assert findings == []


def test_the_name_check_reports_both_inventory_parts(tmp_path: Path):
    exported = min(REMOVED_NAMES)
    helper = min(HELPER_NAMES - REMOVED_NAMES)
    sample = tmp_path / "defines_names.py"
    sample.write_text(
        f"def {exported}(): ...\nasync def {helper}(): ...\ndef _{helper}(): ...\n",
        encoding="utf-8",
    )

    assert inventory_findings(sample) == sorted([(str(sample), exported), (str(sample), helper)])


# AC-003-7: every 3.4.16 package-level name points to Client and the guide


def assert_points_to_client(error: BaseException, name: str) -> None:
    assert type(error) is RemovedNameError
    message = str(error)
    assert f"greenrobin_stocks.{name} " in message
    assert "greenrobin_stocks.Client" in message
    assert "docs/migrating.md" in message


@pytest.mark.parametrize("name", sorted(REMOVED_NAMES))
def test_a_removed_name_points_to_client_on_attribute_access(name: str):
    with pytest.raises(RemovedNameError) as raised:
        getattr(greenrobin_stocks, name)

    assert_points_to_client(raised.value, name)


@pytest.mark.parametrize("name", sorted(REMOVED_NAMES))
def test_a_removed_name_points_to_client_on_from_import(name: str):
    with pytest.raises(RemovedNameError) as raised:
        exec(f"from greenrobin_stocks import {name}", {})  # noqa: S102 -- the import statement is what is tested

    assert_points_to_client(raised.value, name)


# AC-003-7b: a helper 3.4.16 never exported raises Python's ordinary errors


@pytest.mark.parametrize("name", sorted(HELPER_NAMES - REMOVED_NAMES))
def test_an_unexported_helper_raises_the_ordinary_attribute_error(name: str):
    with pytest.raises(AttributeError) as raised:
        getattr(greenrobin_stocks, name)

    assert not isinstance(raised.value, RemovedNameError)
    assert "Client" not in str(raised.value)


@pytest.mark.parametrize("name", sorted(HELPER_NAMES - REMOVED_NAMES))
def test_an_unexported_helper_raises_the_ordinary_import_error(name: str):
    with pytest.raises(ImportError) as raised:
        exec(f"from greenrobin_stocks import {name}", {})  # noqa: S102 -- the import statement is what is tested

    assert not isinstance(raised.value, RemovedNameError)
    assert "Client" not in str(raised.value)
