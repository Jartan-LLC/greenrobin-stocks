"""No test reaches a client's private run method.

A test runs a routine on a client through the core's own drivers: ``run_routine`` from
``tests.harness`` on a client the harness built, ``run_sync`` or ``run_async`` from
``greenrobin_stocks._core`` on one the test built itself. ``private_run_uses`` reads a module's
text and returns each attribute access to the private name whose receiver isn't ``self``, and
each quoted string that is the bare name, so a ``getattr``, a ``setattr``, a patch target and
code inside a string (a child process's script) count too. A ``self`` receiver is left: a core
subclass a test defines stands in for a slot, whose methods run routines through their own core,
as the package's slots do. Over every module under ``tests/`` the walk must find nothing, and
over planted sources exactly what was planted. This module spells the name and its planted
sources by concatenation, so the walk reads it like any other.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).parent
PRIVATE_RUN = "_" + "run"

_ACCESS = re.compile(r"\." + PRIVATE_RUN + r"\b")
_QUOTED = re.compile("(['\"])" + PRIVATE_RUN + r"\1")
_SELF_BEFORE = re.compile(r"(?<![\w.])self\s*$")


def private_run_uses(source: str) -> list[tuple[int, str]]:
    """Each line of ``source`` that reaches the private run method, as ``(number, line)``.

    Args:
        source: A module's text.

    Returns:
        The lines in source order, each once, stripped.
    """
    found: list[tuple[int, str]] = []
    for number, line in enumerate(source.splitlines(), start=1):
        accesses = [m for m in _ACCESS.finditer(line) if not _SELF_BEFORE.search(line[: m.start()])]
        if accesses or _QUOTED.search(line):
            found.append((number, line.strip()))
    return found


def test_no_module_under_tests_reaches_the_private_run_method():
    uses = {
        str(path.relative_to(TESTS)): found
        for path in sorted(TESTS.rglob("*.py"))
        if (found := private_run_uses(path.read_text(encoding="utf-8")))
    }

    assert uses == {}


@pytest.mark.parametrize(
    "line",
    [
        f"holder.{PRIVATE_RUN}(routine)",
        f'getattr(holder, "{PRIVATE_RUN}")',
        f"setattr(holder, '{PRIVATE_RUN}', replacement)",
        f"pool.submit(holder.{PRIVATE_RUN}, routine)",
        f"keyed(holder).{PRIVATE_RUN}(routine)",
        f'monkeypatch.setattr("greenrobin_stocks.Client.{PRIVATE_RUN}", replacement)',
        f'CHILD = "print(holder.{PRIVATE_RUN}(routine))"',
        f"self.holder.{PRIVATE_RUN}(routine)",
        f"self.{PRIVATE_RUN}(first); holder.{PRIVATE_RUN}(second)",
    ],
)
def test_a_planted_access_is_found(line: str):
    source = f"import pytest\n\n\ndef case(holder, pool, routine):\n    {line}\n"

    assert private_run_uses(source) == [(5, line)]


@pytest.mark.parametrize(
    "line",
    [
        f"return self.{PRIVATE_RUN}(routine)",
        f"return await self.{PRIVATE_RUN}(routine)",
        f"self.{PRIVATE_RUN}_count += 1",
        f"holder.{PRIVATE_RUN}ning = True",
        f'name = "{PRIVATE_RUN}ner"',
        "run_routine(holder, routine)",
    ],
)
def test_a_self_access_or_another_name_is_left(line: str):
    source = f"class Slot:\n    def method(self, holder, routine):\n        {line}\n"

    assert private_run_uses(source) == []
