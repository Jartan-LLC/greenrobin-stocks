"""Tests for the suite's per-test hang bound, pytest's `faulthandler_timeout`.

A test running past the bound gets every thread's traceback dumped to stderr. The bound
reports; it doesn't stop or fail the test, so a hang still runs to the CI job's
`timeout-minutes`.
"""

import os
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def test_the_suite_bounds_each_test_at_300_seconds(pytestconfig: pytest.Config) -> None:
    settings = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert settings["tool"]["pytest"]["ini_options"]["faulthandler_timeout"] == 300
    # pytest declares the key as float | str; this is the value the running session uses.
    assert float(pytestconfig.getini("faulthandler_timeout")) == 300.0


def test_a_test_past_the_bound_is_reported_with_its_traceback(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN a child run that neither writes coverage data nor counts toward the floor
    for name in list(os.environ):
        if name.startswith(("COV_CORE_", "COVERAGE_")) or name == "PYTEST_ADDOPTS":
            monkeypatch.delenv(name)
    pytester.makepyfile(
        test_hang="""
        import time

        def test_hangs():
            time.sleep(2)
        """
    )

    # WHEN it runs a test sleeping past a bound lowered to one second
    result = pytester.runpytest_subprocess("-p", "no:cacheprovider", "-o", "faulthandler_timeout=1")

    # THEN the dump names the bound and the hanging test's frame, and the test still passes
    result.stderr.fnmatch_lines(["*Timeout (0:00:01)!*", '*test_hang.py", line * in test_hangs*'])
    assert result.ret == pytest.ExitCode.OK
