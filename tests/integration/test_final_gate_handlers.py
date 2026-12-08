"""The final-gate tool's broad handlers let a lost session through, checked on the syntax trees.

A ``FullLoginRequiredError`` must stop the run, which then prints the setup command and the
orders still open. A broad handler that caught it would turn a lost session into a skip, an
empty read or a stop with the wrong cause, so in every module of the tool each handler of
``Exception``, ``BaseException`` or everything comes after an ``except FullLoginRequiredError:``
in the same ``try`` whose body is a bare ``raise`` (any other body would swallow it there
instead), or itself ends in a bare ``raise`` with no other way out, as the run's last handler
does. A module added to the tool later is held to the same rule.

The live suite's read cases are held to it too: the live runner stops the run on a
``FullLoginRequiredError`` a case raises, and a case's broad handler that caught it would
report a lost session as a value.
"""

import ast
from pathlib import Path

import pytest

from greenrobin_stocks import FullLoginRequiredError
from tests.integration.final_gate.attempt import attempt

pytestmark = pytest.mark.unit

FINAL_GATE = Path(__file__).resolve().parent / "final_gate"
CASES = Path(__file__).resolve().parent / "cases"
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


def _reraises(handler: ast.ExceptHandler) -> bool:
    match handler.body:
        case [ast.Raise(exc=None)]:
            return True
        case _:
            return False


def _passes_on(handler: ast.ExceptHandler) -> bool:
    last = handler.body[-1]
    if not isinstance(last, ast.Raise) or last.exc is not None:
        return False
    return not any(
        isinstance(node, ast.Return | ast.Break | ast.Continue)
        or (isinstance(node, ast.Raise) and node.exc is not None)
        for statement in handler.body
        for node in ast.walk(statement)
    )


def unguarded(source: str) -> list[int]:
    """Give the lines of broad handlers that no earlier re-raise of the login error precedes."""
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Try | ast.TryStar):
            continue
        guarded = False
        for handler in node.handlers:
            caught = _caught(handler)
            if caught & BROAD and not guarded and not _passes_on(handler):
                lines.append(handler.lineno)
            guarded = guarded or (LOGIN_ERROR in caught and _reraises(handler))
    return lines


@pytest.mark.parametrize(
    ("directory", "known"),
    [
        pytest.param(FINAL_GATE, "run.py", id="final-gate"),
        pytest.param(CASES, "streaming.py", id="cases"),
    ],
)
def test_every_broad_handler_lets_the_login_error_through(directory: Path, known: str) -> None:
    modules = sorted(directory.glob("*.py"))

    assert directory / known in modules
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
        pytest.param(
            "try:\n    f()\nexcept FullLoginRequiredError:\n    return None\n"
            "except Exception:\n    pass\n",
            [5],
            id="login-error-returned",
        ),
        pytest.param(
            "try:\n    f()\nexcept FullLoginRequiredError:\n    pass\nexcept Exception:\n    pass\n",
            [5],
            id="login-error-swallowed",
        ),
        pytest.param(
            "try:\n    f()\nexcept FullLoginRequiredError:\n    raise RuntimeError\n"
            "except Exception:\n    pass\n",
            [5],
            id="login-error-raised-as-another",
        ),
        pytest.param(
            "try:\n    f()\nexcept FullLoginRequiredError:\n    log()\n    raise\n"
            "except Exception:\n    pass\n",
            [6],
            id="login-error-handled-before-raise",
        ),
        pytest.param(
            "try:\n    f()\nexcept Exception:\n    log()\n    raise\n", [], id="broad-reraised"
        ),
        pytest.param(
            "try:\n    f()\nexcept Exception:\n    if g():\n        return None\n    raise\n",
            [3],
            id="broad-returned-before-reraise",
        ),
        pytest.param(
            "try:\n    f()\nexcept Exception:\n    if g():\n        raise KeyError\n    raise\n",
            [3],
            id="broad-raised-as-another-before-reraise",
        ),
        pytest.param("try:\n    f()\nexcept KeyError:\n    pass\n", [], id="narrow"),
    ],
)
def test_unguarded_names_each_broad_handler_the_login_error_does_not_precede(
    source: str, expected: list[int]
) -> None:
    assert unguarded(source) == expected


def test_attempt_lets_a_lost_session_through_and_gives_failed_for_any_other_failure() -> None:
    def lost() -> str:
        raise FullLoginRequiredError

    def broken() -> str:
        raise KeyError("x")

    with pytest.raises(FullLoginRequiredError):
        attempt(lost, lambda exc: f"failed: {type(exc).__name__}")
    assert attempt(broken, lambda exc: f"failed: {type(exc).__name__}") == "failed: KeyError"
    assert attempt(lambda: "read", lambda exc: f"failed: {type(exc).__name__}") == "read"
