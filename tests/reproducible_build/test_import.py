"""Importing the check's modules only defines names, and they import the standard library.

pytest's ``--doctest-modules`` imports every module under ``tests/``, so an import that
built, listed files or waited would run on every ``make test``.
"""

import ast
import importlib
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

PACKAGE = "tests.reproducible_build"
MODULES = (PACKAGE, f"{PACKAGE}.compare", f"{PACKAGE}.check")


def test_importing_the_modules_afresh_starts_no_process_and_waits_for_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def recorder(name: str) -> object:
        def record(*args: object, **kwargs: object) -> None:
            calls.append(name)

        return record

    for name in ("run", "Popen"):
        monkeypatch.setattr(subprocess, name, recorder(f"subprocess.{name}"))
    monkeypatch.setattr(time, "sleep", recorder("time.sleep"))
    # The fresh import rebinds the package on ``tests``; this puts the old one back after.
    monkeypatch.delattr(PACKAGE)
    for module in MODULES:
        monkeypatch.delitem(sys.modules, module, raising=False)

    for module in MODULES:
        importlib.import_module(module)

    assert calls == []
    assert all(module in sys.modules for module in MODULES)


def imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module)
    return roots


@pytest.mark.parametrize("module", MODULES)
def test_each_module_imports_the_standard_library_and_its_own_package_only(
    module: str,
) -> None:
    path = Path(importlib.import_module(module).__file__ or "")

    imported = imported_roots(path)

    outside = {
        name
        for name in imported
        if name.split(".")[0] not in sys.stdlib_module_names and not name.startswith(f"{PACKAGE}.")
    }
    assert outside == set()
    assert not any(name.split(".")[0] == "greenrobin_stocks" for name in imported)
