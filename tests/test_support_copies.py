"""The suite's shared support has one definition, in ``tests/support.py``, and no test reads
package metadata at import.

Four checks read each test module's source with ``ast`` and return the lines that break a rule:

- a module-level ``REMOVED``, ``ABSENT``, ``MISSING`` or ``LEFT_OUT`` bound to ``object()``: a copy
  of the one sentinel;
- a ``skipif`` marker whose condition is true on Windows, however it tests the platform
  (``sys.platform``, ``os.name``, ``platform.system()``, compared or through ``startswith``,
  given as an expression or as a condition string): a copy of the one Windows skip marker;
- a module-level string constant whose name holds ``LETTER``: a copy of the lettered-account set;
- a call into ``importlib.metadata`` evaluated when the module imports (a module statement, a class
  body, a decorator, a default or an annotation), the callee resolved through the module's imports
  and their aliases. A call inside a function body runs when a test does, so it is left alone.

Over every module under ``tests/`` but ``tests/support.py`` each must find nothing, and over a
sample written to ``tmp_path`` exactly what was planted.
"""

import ast
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from tests.support import REMOVED, edited, posix_only

pytestmark = pytest.mark.unit

TESTS_DIR = Path(__file__).parent
SENTINEL_NAMES = {"REMOVED", "ABSENT", "MISSING", "LEFT_OUT"}
# Each platform value that names Windows, by the expression that reads the platform.
WINDOWS_VALUES = {"sys.platform": "win32", "os.name": "nt", "platform.system()": "Windows"}

Check = Callable[[str], list[int]]


def _assigned(statement: ast.stmt) -> Iterator[tuple[str, ast.expr | None]]:
    """Yield each name a module-level assignment binds, with the value bound to it."""
    if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
        yield statement.target.id, statement.value
    elif isinstance(statement, ast.Assign):
        for target in statement.targets:
            if isinstance(target, ast.Name):
                yield target.id, statement.value
            elif isinstance(target, ast.Tuple) and isinstance(statement.value, ast.Tuple):
                for element, value in zip(target.elts, statement.value.elts, strict=False):
                    if isinstance(element, ast.Name):
                        yield element.id, value


def sentinel_copies(source: str) -> list[int]:
    """Return the lines binding a module-level ``SENTINEL_NAMES`` name to ``object()``."""
    return [
        statement.lineno
        for statement in ast.parse(source).body
        for name, value in _assigned(statement)
        if name in SENTINEL_NAMES
        and isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id == "object"
        and not value.args
    ]


def lettered_constants(source: str) -> list[int]:
    """Return the lines binding a module-level string constant whose name holds ``LETTER``."""
    return [
        statement.lineno
        for statement in ast.parse(source).body
        for name, value in _assigned(statement)
        if "LETTER" in name and isinstance(value, ast.Constant) and isinstance(value.value, str)
    ]


def _platform_read(node: ast.expr) -> str | None:
    """Return ``node``'s spelling when it reads the platform (a ``WINDOWS_VALUES`` key)."""
    if isinstance(node, ast.Call) and not node.args:
        inner = _platform_read(node.func)
        return f"{inner}()" if inner == "platform.system" else None
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        spelled = f"{node.value.id}.{node.attr}"
        return spelled if spelled in {"sys.platform", "os.name", "platform.system"} else None
    return None


def _true_on_windows(node: ast.expr) -> bool | None:
    """Return whether a platform test is true on Windows, or ``None`` when ``node`` isn't one."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "startswith" and _platform_read(node.func.value) == "sys.platform":
            if len(node.args) != 1:
                return None
            [prefix] = node.args
            return isinstance(prefix, ast.Constant) and "win32".startswith(str(prefix.value))
        return None
    if not (isinstance(node, ast.Compare) and len(node.ops) == 1):
        return None
    left, right, op = node.left, node.comparators[0], node.ops[0]
    if _platform_read(left) is None:
        left, right = right, left
    read = _platform_read(left)
    if read is None or not isinstance(right, ast.Constant) or type(op) not in {ast.Eq, ast.NotEq}:
        return None
    return (right.value == WINDOWS_VALUES[read]) == isinstance(op, ast.Eq)


def _skips_on_windows(condition: ast.expr, positive: bool = True) -> bool:
    """Return whether ``condition`` holds a platform test that makes it true on Windows."""
    if isinstance(condition, ast.Constant) and isinstance(condition.value, str):
        return _skips_on_windows(ast.parse(condition.value, mode="eval").body, positive)
    if isinstance(condition, ast.UnaryOp) and isinstance(condition.op, ast.Not):
        return _skips_on_windows(condition.operand, not positive)
    if isinstance(condition, ast.BoolOp):
        return any(_skips_on_windows(value, positive) for value in condition.values)
    return _true_on_windows(condition) is positive


def windows_skips(source: str) -> list[int]:
    """Return the lines of each ``skipif`` marker whose condition is true on Windows."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        conditions = [*node.args[:1], *(k.value for k in node.keywords if k.arg == "condition")]
        if node.func.attr == "skipif" and any(_skips_on_windows(c) for c in conditions):
            lines.append(node.lineno)
    return lines


def _evaluated_at_import(node: ast.AST) -> Iterator[ast.AST]:
    """Yield ``node`` and every node under it that runs when its module imports."""
    yield node
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        parts = [*node.decorator_list, node.args, *([node.returns] if node.returns else [])]
    elif isinstance(node, ast.Lambda):
        parts = [node.args]
    else:
        parts = list(ast.iter_child_nodes(node))
    for part in parts:
        yield from _evaluated_at_import(part)


def _dotted(node: ast.expr, bound: dict[str, str]) -> str | None:
    """Return the module path ``node`` names through the imports in ``bound``, if any."""
    if isinstance(node, ast.Name):
        return bound.get(node.id)
    if isinstance(node, ast.Attribute):
        owner = _dotted(node.value, bound)
        return f"{owner}.{node.attr}" if owner else None
    return None


def import_time_metadata_calls(source: str) -> list[int]:
    """Return the lines of each ``importlib.metadata`` call that runs when the module imports."""
    nodes = list(_evaluated_at_import(ast.parse(source)))
    bound: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bound[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]
                    bound[top] = top
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                bound[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return [
        node.lineno
        for node in nodes
        if isinstance(node, ast.Call)
        and (_dotted(node.func, bound) or "").startswith("importlib.metadata.")
    ]


CHECKS: dict[str, Check] = {
    "sentinel": sentinel_copies,
    "windows-skip": windows_skips,
    "lettered": lettered_constants,
    "metadata-at-import": import_time_metadata_calls,
}


def findings(check: Check, root: Path) -> list[str]:
    """Return ``path:line`` for each line ``check`` finds in a module under ``root``.

    ``root``'s own ``support.py`` holds the one definition of each, so it is skipped.
    """
    return [
        f"{path.relative_to(root).as_posix()}:{line}"
        for path in sorted(root.rglob("*.py"))
        if path != root / "support.py"
        for line in check(path.read_text(encoding="utf-8"))
    ]


@pytest.mark.parametrize("check", CHECKS.values(), ids=CHECKS.keys())
def test_no_test_module_holds_a_copy_or_reads_metadata_at_import(check: Check):
    assert findings(check, TESTS_DIR) == []


# Each planted module, with the lines each check must find in it. A copy in a package's own
# support.py counts; the same code in a function body, or in the root support.py, doesn't.
PLANTED = {
    "pkg/support.py": (
        "from typing import Any\n"  # 1
        "REMOVED: Any = object()\n"  # 2
        "ABSENT = object()\n"  # 3
        "MISSING = object()\n"  # 4
        "LETTERED = '5QR00002'\n"  # 5
        "LETTERED_LOWER, OTHER = '5qr00002', 3\n"  # 6
        "ACCOUNT_LETTERS: str = '5QR90001'\n"  # 7
        "LEFT_OUT = object()\n"  # 8
    ),
    "pkg/test_markers.py": (
        "import os, platform, sys\n"  # 1
        "import pytest\n"  # 2
        "a = pytest.mark.skipif(sys.platform == 'win32', reason='a')\n"  # 3
        "b = pytest.mark.skipif(os.name == 'nt', reason='b')\n"  # 4
        "c = pytest.mark.skipif(os.name != 'posix', reason='c')\n"  # 5
        "d = pytest.mark.skipif(sys.platform.startswith('win'), reason='d')\n"  # 6
        "e = pytest.mark.skipif(platform.system() == 'Windows', reason='e')\n"  # 7
        "f = pytest.mark.skipif(condition='win32' == sys.platform, reason='f')\n"  # 8
        "g = pytest.mark.skipif(\"sys.platform == 'win32'\", reason='g')\n"  # 9
        "h = pytest.mark.skipif(not (os.name == 'posix'), reason='h')\n"  # 10
        "i = pytest.mark.skipif(sys.platform == 'win32' or 1 == 2, reason='i')\n"  # 11
        "j = pytest.mark.skipif(os.name != 'nt', reason='windows only')\n"  # 12
        "k = pytest.mark.skipif(sys.platform != 'win32' and 1 == 2, reason='not windows')\n"  # 13
        "l = pytest.mark.skipif(not sys.platform.startswith('win'), reason='not windows')\n"  # 14
        "m = pytest.mark.skipif(sys.version_info < (3, 12), reason='version')\n"  # 15
        "def test_x():\n"  # 16
        "    if sys.platform == 'win32':\n"  # 17
        "        pass\n"  # 18
        "    n = pytest.mark.skipif(sys.platform == 'win32', reason='n')\n"  # 19
        "o = pytest.mark.skipif(sys.platform.startswith(), reason='o')\n"  # 20
    ),
    "pkg/test_metadata.py": (
        "import importlib.metadata\n"  # 1
        "from importlib import metadata as md\n"  # 2
        "from importlib.metadata import version as v, metadata\n"  # 3
        "import pytest\n"  # 4
        "A = importlib.metadata.version('x')\n"  # 5
        "class C:\n"  # 6
        "    B = md.version('x')\n"  # 7
        "    def method(self, d=v('x')) -> None:\n"  # 8
        "        md.version('x')\n"  # 9
        "@pytest.mark.parametrize('m', [metadata('x')])\n"  # 10
        "def test_y(m: object) -> None:\n"  # 11
        "    importlib.metadata.version('x')\n"  # 12
        "    v('x')\n"  # 13
        "f = lambda: md.version('x')\n"  # 14
    ),
    "support.py": (
        "import importlib.metadata\n"
        "import sys\n"
        "import pytest\n"
        "REMOVED = object()\n"
        "LETTERED = '5QR00002'\n"
        "MARK = pytest.mark.skipif(sys.platform == 'win32', reason='r')\n"
        "URL = importlib.metadata.version('x')\n"
    ),
}

EXPECTED = {
    "sentinel": [f"pkg/support.py:{line}" for line in (2, 3, 4, 8)],
    "windows-skip": [f"pkg/test_markers.py:{line}" for line in (3, 4, 5, 6, 7, 8, 9, 10, 11, 19)],
    "lettered": ["pkg/support.py:5", "pkg/support.py:6", "pkg/support.py:7"],
    "metadata-at-import": [f"pkg/test_metadata.py:{line}" for line in (5, 7, 8, 10)],
}


@pytest.mark.parametrize("name", CHECKS.keys())
def test_each_check_finds_exactly_its_planted_cases(tmp_path: Path, name: str):
    for relative, source in PLANTED.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    assert findings(CHECKS[name], tmp_path) == EXPECTED[name]


def test_edited_sets_each_field_and_leaves_out_a_removed_one():
    payload = {"kept": 1, "changed": 2, "dropped": 3}

    result = edited(payload, changed=20, dropped=REMOVED, added=4, never_there=REMOVED)

    assert result is payload
    assert payload == {"kept": 1, "changed": 20, "added": 4}


def test_edited_takes_a_field_named_payload():
    assert edited({"payload": 1}, payload=2) == {"payload": 2}


@pytest.mark.parametrize(
    ("platform", "skipped"), [("win32", True), ("linux", False), ("darwin", False)]
)
def test_posix_only_skips_on_windows_with_its_reason(
    monkeypatch: pytest.MonkeyPatch, platform: str, skipped: bool
):
    monkeypatch.setattr(sys, "platform", platform)

    marker = posix_only("POSIX file modes")

    assert marker.name == "skipif"
    assert marker.args == (skipped,)
    assert marker.kwargs == {"reason": "POSIX file modes"}
