"""What the live suite's files may read, checked on their syntax trees, not on their text.

Every Python file under ``tests/integration/`` but this one is held to each property, so a
file added later is too. A string is never a finding: a test may write a synthetic
``.env`` and a docstring may name the variables. The properties, numbered as the failures
name them:

1. No file uses a TOTP code: no ``pyotp`` import and no ``mfa_code`` name.
2. Only the setup module imports ``dotenv``.
3. Only the setup module calls ``read_env``, so only it reads ``.env``.
4. No file asks for a password on the terminal: nothing calls ``getpass.getpass``.
5. Only the setup module calls ``login`` with arguments, so only it sends a password.
6. The setup module's top level holds only its docstring, imports, definitions, assignments
   and the ``__main__`` guard.
"""

import ast
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

INTEGRATION = Path(__file__).resolve().parent
SETUP = INTEGRATION / "setup_session.py"

Check = Callable[[Path, ast.Module], Iterator[str]]


def _called_name(call: ast.Call) -> str | None:
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _imported_roots(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name.split(".")[0] for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
        return [node.module.split(".")[0]]
    return []


def _identifier(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.arg | ast.keyword):
        return node.arg
    return None


def no_totp(_path: Path, tree: ast.Module) -> Iterator[str]:
    """Property 1: no pyotp import, and no ``mfa_code`` name, attribute, argument or keyword."""
    for node in ast.walk(tree):
        if "pyotp" in _imported_roots(node):
            yield "property 1: imports pyotp"
        if _identifier(node) == "mfa_code":
            yield "property 1: uses mfa_code"


def dotenv_in_setup_only(path: Path, tree: ast.Module) -> Iterator[str]:
    """Property 2: only the setup imports ``dotenv``."""
    if path == SETUP:
        return
    for node in ast.walk(tree):
        if "dotenv" in _imported_roots(node):
            yield "property 2: imports dotenv"


def read_env_in_setup_only(path: Path, tree: ast.Module) -> Iterator[str]:
    """Property 3: only the setup calls ``read_env``; others may only assign it."""
    if path == SETUP:
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _called_name(node) == "read_env":
            yield "property 3: calls read_env"


def no_password_prompt(_path: Path, tree: ast.Module) -> Iterator[str]:
    """Property 4: nothing calls ``getpass.getpass``; the live login only assigns it."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _called_name(node) == "getpass":
            yield "property 4: calls getpass.getpass"


def login_arguments_in_setup_only(path: Path, tree: ast.Module) -> Iterator[str]:
    """Property 5: only the setup calls ``login`` with an argument, so only it sends a password."""
    if path == SETUP:
        return
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "login"
            and (node.args or node.keywords)
        ):
            yield "property 5: calls login with arguments"


def _is_main_guard(node: ast.stmt) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    test = node.test
    return (
        isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Constant)
        and test.comparators[0].value == "__main__"
    )


_DEFINITIONS = (
    ast.Import,
    ast.ImportFrom,
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.Assign,
    ast.AnnAssign,
)


def setup_acts_only_as_main(path: Path, tree: ast.Module) -> Iterator[str]:
    """Property 6: the setup's top level holds imports, definitions, assignments and the guard."""
    if path.name != SETUP.name:
        return
    for index, node in enumerate(tree.body):
        docstring = (
            index == 0
            and isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        )
        if not (docstring or isinstance(node, _DEFINITIONS) or _is_main_guard(node)):
            yield f"property 6: top-level statement at line {node.lineno}"


CHECKS: tuple[Check, ...] = (
    no_totp,
    dotenv_in_setup_only,
    read_env_in_setup_only,
    no_password_prompt,
    login_arguments_in_setup_only,
    setup_acts_only_as_main,
)


def findings(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [f"{path.name}: {finding}" for check in CHECKS for finding in check(path, tree)]


def live_files() -> list[Path]:
    return sorted(p for p in INTEGRATION.rglob("*.py") if p != Path(__file__).resolve())


def test_every_live_file_holds_every_reading_property() -> None:
    files = live_files()

    assert SETUP in files
    assert [finding for path in files for finding in findings(path)] == []


@pytest.mark.parametrize(
    ("name", "source", "expected"),
    [
        ("sample.py", "import pyotp\n", "property 1: imports pyotp"),
        ("sample.py", "from pyotp.totp import TOTP\n", "property 1: imports pyotp"),
        ("sample.py", "send(mfa_code=code)\n", "property 1: uses mfa_code"),
        ("sample.py", "def f(mfa_code): pass\n", "property 1: uses mfa_code"),
        ("sample.py", "x = options.mfa_code\n", "property 1: uses mfa_code"),
        ("sample.py", "from dotenv import dotenv_values\n", "property 2: imports dotenv"),
        ("sample.py", "import dotenv\n", "property 2: imports dotenv"),
        ("sample.py", "setup_session.read_env(path)\n", "property 3: calls read_env"),
        ("sample.py", "read_env(path)\n", "property 3: calls read_env"),
        ("sample.py", "getpass.getpass()\n", "property 4: calls getpass.getpass"),
        ("sample.py", "client.login(user, pw)\n", "property 5: calls login with arguments"),
        ("sample.py", "client.login(username=u)\n", "property 5: calls login with arguments"),
        ("setup_session.py", "main()\n", "property 6: top-level statement at line 1"),
        (
            "setup_session.py",
            '"""Doc."""\nif True:\n    main()\n',
            "property 6: top-level statement at line 2",
        ),
    ],
)
def test_each_property_names_the_file_that_breaks_it(
    tmp_path: Path, name: str, source: str, expected: str
) -> None:
    sample = tmp_path / name
    sample.write_text(source, encoding="utf-8")

    assert findings(sample) == [f"{name}: {expected}"]


@pytest.mark.parametrize(
    "source",
    [
        'ENV = "ROBINHOOD_PASSWORD=x\\nmfa_code pyotp dotenv"\n',
        "monkeypatch.setattr(setup_session, 'read_env', raiser)\n",
        "getpass.getpass = raiser\n",
        "client.login()\n",
        "answer = input('Type yes: ')\n",
    ],
)
def test_strings_assignments_and_bare_calls_are_not_findings(tmp_path: Path, source: str) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(source, encoding="utf-8")

    assert findings(sample) == []
