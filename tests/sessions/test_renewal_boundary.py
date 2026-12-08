"""The renewal boundary, read from the sessions package's source with ``ast``.

One rotation per shared session file rests on one entry point: only ``renewal.py`` builds the
refresh grant, the session file is saved only by a login's commit and by ``renew``, no request
the slot sends calls the session hook (``renew`` holds the named lock, which isn't re-entrant),
and the slot imports only the package's private modules.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

import greenrobin_stocks._sessions as sessions_package

pytestmark = pytest.mark.unit

SESSIONS = Path(sessions_package.__file__).parent
SENDERS = {"request", "exchange", "read_document", "paginate"}


def modules() -> Iterator[tuple[str, ast.Module]]:
    for path in sorted(SESSIONS.glob("*.py")):
        yield path.name, ast.parse(path.read_text(encoding="utf-8"))


def enclosing_functions(tree: ast.Module) -> Iterator[tuple[str, ast.AST]]:
    """Every node with the name of the top-level function or method it sits in."""
    for top in ast.walk(tree):
        if isinstance(top, ast.FunctionDef | ast.AsyncFunctionDef):
            for node in ast.walk(top):
                yield top.name, node


def called_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def is_refresh_grant(node: ast.Dict) -> bool:
    return any(
        isinstance(key, ast.Constant)
        and key.value == "grant_type"
        and isinstance(value, ast.Constant)
        and value.value == "refresh_token"
        for key, value in zip(node.keys, node.values, strict=True)
    )


def test_only_renewal_py_builds_the_refresh_grant() -> None:
    builders = {
        name
        for name, tree in modules()
        for node in ast.walk(tree)
        if isinstance(node, ast.Dict) and is_refresh_grant(node)
    }

    assert builders == {"renewal.py"}


def test_the_session_file_is_saved_only_by_a_login_s_commit_and_by_renewal() -> None:
    savers = {
        (name, function)
        for name, tree in modules()
        if name != "store.py"
        for function, node in enclosing_functions(tree)
        if isinstance(node, ast.Call) and called_name(node) == "save"
    }

    assert {name for name, _ in savers} <= {"login.py", "renewal.py"}
    assert {function for name, function in savers if name == "login.py"} <= {"_save"}
    assert any(name == "renewal.py" for name, _ in savers)


def test_every_request_the_slot_sends_passes_hooked_false() -> None:
    sends = [
        (name, node)
        for name, tree in modules()
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and called_name(node) in SENDERS
    ]

    assert any(name == "renewal.py" for name, _ in sends)
    for name, node in sends:
        hooked = [keyword.value for keyword in node.keywords if keyword.arg == "hooked"]
        assert len(hooked) == 1, f"{name}:{node.lineno} sends without hooked=False"
        assert isinstance(hooked[0], ast.Constant), f"{name}:{node.lineno} computes hooked"
        assert hooked[0].value is False, f"{name}:{node.lineno} sends a hooked request"


def test_the_slot_imports_only_private_modules() -> None:
    for name, tree in modules():
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                imported = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
            elif isinstance(node, ast.Import):
                imported = [alias.name for alias in node.names]
            else:
                continue
            for module in imported:
                parts = module.split(".")
                if parts[0] != "greenrobin_stocks" or len(parts) < 2:
                    continue
                assert parts[1].startswith("_"), f"{name} imports {module}"
