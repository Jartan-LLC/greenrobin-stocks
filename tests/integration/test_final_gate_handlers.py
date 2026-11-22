"""The final-gate tool's broad handlers let a lost session through, checked on the syntax trees.

A ``FullLoginRequiredError`` must stop the run, which then prints the setup command and the
orders still open. A broad handler that caught it would turn a lost session into a skip, an
empty read or a stop with the wrong cause, so in every module of the tool each handler of
``Exception``, ``BaseException`` or everything comes after one of the login error in its
``try``. A module added to the tool later is held to the same rule.
"""

import ast
from pathlib import Path

import pytest

FINAL_GATE = Path(__file__).resolve().parent / "final_gate"
LOGIN_ERROR = "FullLoginRequiredError"
BROAD = frozenset({"Exception", "BaseException"})


def _caught(handler: ast.ExceptHandler) -> set[str]:
    if handler.type is None:
        return {"BaseException"}
    parts = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    names: set[str] = set()
    for part in parts:
        if isinstance(part, ast.Name):
            names.add(part.id)
        elif isinstance(part, ast.Attribute):
            names.add(part.attr)
    return names


def unguarded(source: str) -> list[int]:
    """Give the lines of broad handlers that no earlier handler of the login error precedes."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Try | ast.TryStar):
            continue
        guarded = False
        for handler in node.handlers:
            caught = _caught(handler)
            if caught & BROAD and not guarded:
                lines.append(handler.lineno)
            guarded = guarded or LOGIN_ERROR in caught
    return lines


def test_every_broad_handler_of_the_tool_lets_the_login_error_through() -> None:
    modules = sorted(FINAL_GATE.glob("*.py"))

    assert FINAL_GATE / "run.py" in modules
    found = [
        f"{module.name}:{line}"
        for module in modules
        for line in unguarded(module.read_text(encoding="utf-8"))
    ]
    assert found == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param("try:\n    f()\nexcept Exception:\n    pass\n", [3], id="exception"),
        pytest.param("try:\n    f()\nexcept BaseException:\n    pass\n", [3], id="base"),
        pytest.param("try:\n    f()\nexcept:\n    pass\n", [3], id="bare"),
        pytest.param("try:\n    f()\nexcept (KeyError, Exception):\n    pass\n", [3], id="tuple"),
        pytest.param(
            "try:\n    f()\nexcept (FullLoginRequiredError, Exception):\n    pass\n",
            [3],
            id="caught-together",
        ),
        pytest.param(
            "try:\n    f()\nexcept Exception:\n    pass\nexcept FullLoginRequiredError:\n    raise\n",
            [3],
            id="login-error-after",
        ),
        pytest.param(
            "try:\n    f()\nexcept FullLoginRequiredError:\n    raise\nexcept Exception:\n    pass\n",
            [],
            id="login-error-first",
        ),
        pytest.param(
            "try:\n    f()\nexcept errors.FullLoginRequiredError:\n    raise\n"
            "except Exception:\n    pass\n",
            [],
            id="qualified-login-error",
        ),
        pytest.param("try:\n    f()\nexcept KeyError:\n    pass\n", [], id="narrow"),
    ],
)
def test_unguarded_names_each_broad_handler_the_login_error_does_not_precede(
    source: str, expected: list[int]
) -> None:
    assert unguarded(source) == expected
