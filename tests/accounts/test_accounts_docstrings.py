"""The accounts docstrings: written out in the source, and complete where they name ``is_default``.

Every module, class and function docstring under ``_accounts``, private ones included, is read
from the source, so a docstring built or completed at import would show here as it is written.
"""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from greenrobin_stocks import _accounts

pytestmark = pytest.mark.unit

ACCOUNTS_DIR = Path(_accounts.__file__).parent
# The values ``Account`` reads ``is_default`` from: true and false as such, null and "" as None.
IS_DEFAULT_VALUES = ("``true``", "``false``", "``null``", '``""``')
DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def trees() -> Iterator[tuple[str, ast.Module]]:
    for path in sorted(ACCOUNTS_DIR.rglob("*.py")):
        yield str(path.relative_to(ACCOUNTS_DIR)), ast.parse(path.read_text(encoding="utf-8"))


def docstrings(tree: ast.Module) -> Iterator[tuple[str, str]]:
    for node in ast.walk(tree):
        if isinstance(node, DOCUMENTED):
            doc = ast.get_docstring(node)
            if doc is not None:
                yield getattr(node, "name", "<module>"), doc


def missing_values(doc: str) -> list[str]:
    """The ``is_default`` values ``doc`` doesn't list, if it names the field at all."""
    if "is_default" not in doc:
        return []
    return [value for value in IS_DEFAULT_VALUES if value not in doc]


def doc_assignments(tree: ast.Module) -> list[int]:
    """The lines of every assignment, augmented or plain, to an attribute named ``__doc__``."""
    lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        else:
            continue
        lines.extend(
            node.lineno
            for target in targets
            if isinstance(target, ast.Attribute) and target.attr == "__doc__"
        )
    return lines


def test_each_docstring_naming_is_default_lists_its_values():
    naming = [
        (f"{module}:{name}", doc)
        for module, tree in trees()
        for name, doc in docstrings(tree)
        if "is_default" in doc
    ]
    lacking = {where: missing_values(doc) for where, doc in naming if missing_values(doc)}

    assert naming, "no _accounts docstring names is_default; the walk reads nothing"
    assert lacking == {}


def test_a_docstring_lacking_one_value_is_caught():
    doc = 'Raises when ``is_default`` isn\'t ``true``, ``false``, ``null`` or ``"x"``.'

    assert missing_values(doc) == ['``""``']
    assert missing_values("Reads the account's number.") == []


def test_no_docstring_is_assigned_at_import():
    assigned = {module: lines for module, tree in trees() if (lines := doc_assignments(tree))}

    assert assigned == {}, (
        "write the docstring out; tests/accounts/history/test_history_surface.py's span test "
        "and tests/accounts/holdings/test_holdings_surface.py's absent-values test hold the "
        "written text to SPANS and ABSENT_VALUES"
    )


def test_an_assignment_to_a_docstring_is_caught():
    tree = ast.parse('f.__doc__ = "x"\nf.__doc__ += "y"\ndoc = f.__doc__\n')

    assert doc_assignments(tree) == [1, 2]
