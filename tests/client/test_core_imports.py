"""The import boundary: ``_core``, ``_request`` and ``_clients.py`` never reach a public module.

Read from the source, so an import inside a function or under ``TYPE_CHECKING`` counts too.
"""

import ast
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

import greenrobin_stocks

pytestmark = pytest.mark.unit

PACKAGE = Path(greenrobin_stocks.__file__).parent


def imported(path: Path) -> Iterator[str]:
    """Every module ``path`` imports, as written (absolute imports only, as ruff enforces)."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative import"
            assert node.module is not None
            if node.module == "greenrobin_stocks":
                yield from (f"greenrobin_stocks.{alias.name}" for alias in node.names)
            else:
                yield node.module


def within(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


def is_core_allowed(name: str) -> bool:
    top = name.split(".", maxsplit=1)[0]
    return (
        top != "greenrobin_stocks"
        and (top in sys.stdlib_module_names or top in {"httpx2", "httpcore2"})
    ) or within(name, "greenrobin_stocks._core")


def files(package: str) -> list[Path]:
    found = sorted((PACKAGE / package).rglob("*.py"))
    assert found
    return found


@pytest.mark.parametrize("path", files("_core"), ids=lambda p: p.name)
def test_core_imports_only_the_stdlib_httpx2_httpcore2_and_itself(path: Path):
    assert [name for name in imported(path) if not is_core_allowed(name)] == []


# entries.py's POST-reply reader catches a builder's UnreadableFieldError. That module is a
# leaf importing only _core (test below), so it opens no path to a public module.
MODELS_ERRORS = "greenrobin_stocks._models.errors"


def is_request_allowed(name: str) -> bool:
    return (
        is_core_allowed(name) or within(name, "greenrobin_stocks._request") or name == MODELS_ERRORS
    )


@pytest.mark.parametrize("path", files("_request"), ids=lambda p: p.name)
def test_request_slot_imports_only_the_stdlib_httpx2_core_and_itself(path: Path):
    assert [name for name in imported(path) if not is_request_allowed(name)] == []


def test_the_request_slot_may_import_only_the_model_errors_leaf():
    assert is_request_allowed(MODELS_ERRORS)
    assert not is_request_allowed("greenrobin_stocks._models")
    assert not is_request_allowed("greenrobin_stocks._models.base")
    assert not is_request_allowed(f"{MODELS_ERRORS}.sub")


def test_the_model_errors_module_imports_only_core():
    names = list(imported(PACKAGE / "_models" / "errors.py"))

    assert names
    assert [name for name in names if not within(name, "greenrobin_stocks._core")] == []


def test_the_request_slot_may_import_httpx2_and_its_submodules():
    assert is_request_allowed("httpx2")
    assert is_request_allowed("httpx2._exceptions")
    assert is_request_allowed("greenrobin_stocks._request.retry")
    assert not is_request_allowed("greenrobin_stocks._clients")


def is_slot(name: str) -> bool:
    """A slot package: a ``greenrobin_stocks._<slot>`` package other than ``_core``."""
    parts = name.split(".")
    return (
        len(parts) == 2
        and parts[0] == "greenrobin_stocks"
        and parts[1].startswith("_")
        and (PACKAGE / parts[1] / "__init__.py").is_file()
    )


def test_the_composition_imports_only_core_and_the_slots():
    package_imports = [
        name for name in imported(PACKAGE / "_clients.py") if within(name, "greenrobin_stocks")
    ]
    assert "greenrobin_stocks._request" in package_imports
    assert [
        name
        for name in package_imports
        if not within(name, "greenrobin_stocks._core") and not is_slot(name)
    ] == []


def test_the_slot_rule_refuses_public_modules_and_the_composition():
    assert is_slot("greenrobin_stocks._ipo")
    assert not is_slot("greenrobin_stocks.request")
    assert not is_slot("greenrobin_stocks.globals")
    assert not is_slot("greenrobin_stocks._clients")


def test_the_walk_sees_a_public_module_import(tmp_path: Path):
    source = tmp_path / "sample.py"
    source.write_text(
        "from greenrobin_stocks import globals\ndef f():\n    import greenrobin_stocks.request\n",
        encoding="utf-8",
    )

    names = list(imported(source))

    assert names == ["greenrobin_stocks.globals", "greenrobin_stocks.request"]
    assert not any(is_core_allowed(name) for name in names)
    assert not any(is_request_allowed(name) for name in names)
