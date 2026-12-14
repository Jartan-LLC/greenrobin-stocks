"""Readers of a source module's imports, for the tests that check which modules a slot imports."""

import ast
from collections.abc import Iterator
from pathlib import Path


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


def is_slot_import_forbidden(name: str) -> bool:
    """The root, ``_clients`` and any module without a leading ``_`` are off limits."""
    if name == "greenrobin_stocks":
        return True
    if not within(name, "greenrobin_stocks"):
        return False
    first = name.split(".")[1]
    return first == "_clients" or not first.startswith("_")
