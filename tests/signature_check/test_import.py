"""Importing the check's modules only defines names, and they import the standard library.

pytest's ``--doctest-modules`` imports every module under ``tests/``, so an import that
started a process, read git or read a surface would run on every ``make test``.
"""

import ast
import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

PACKAGE = "tests.signature_check"
MODULES = (
    PACKAGE,
    *(
        f"{PACKAGE}.{name}"
        for name in ("records", "versions", "rule", "child", "baseline", "check")
    ),
)


def test_importing_the_modules_afresh_starts_no_process_and_leaves_the_path_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def recorder(name: str) -> object:
        def record(*args: object, **kwargs: object) -> None:
            calls.append(name)

        return record

    for name in ("run", "Popen"):
        monkeypatch.setattr(subprocess, name, recorder(f"subprocess.{name}"))
    monkeypatch.setattr(os, "system", recorder("os.system"))
    # The fresh import rebinds the package on ``tests``; this puts the old one back after.
    monkeypatch.delattr(PACKAGE)
    for module in MODULES:
        monkeypatch.delitem(sys.modules, module, raising=False)
    path = list(sys.path)

    for module in MODULES:
        importlib.import_module(module)

    assert calls == []
    assert sys.path == path
    assert all(module in sys.modules for module in MODULES)


def module_level_imports(path: Path) -> set[str]:
    """The modules a file's own top-level import statements name."""
    names: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("module", MODULES)
def test_each_module_imports_the_standard_library_and_its_own_package_only(
    module: str,
) -> None:
    path = Path(importlib.import_module(module).__file__ or "")

    imported = module_level_imports(path)

    outside = {
        name
        for name in imported
        if name.split(".")[0] not in sys.stdlib_module_names and not name.startswith(f"{PACKAGE}.")
    }
    assert outside == set()
