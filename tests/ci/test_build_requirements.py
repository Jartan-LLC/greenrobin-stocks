"""Tests that ``ci/build-requirements.txt`` pins what ``[build-system] requires`` pins.

Every build passes the file as ``--build-constraints`` with ``--require-hashes``, so a pin that
differs from ``requires``, or one without a hash, fails the build. These tests name the
mismatch without running a build.
"""

import tomllib
from pathlib import Path

import pytest

# pytest, the test runner, requires packaging.
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def pin(line: str) -> tuple[str, str]:
    requirement = Requirement(line)
    return canonicalize_name(requirement.name), str(requirement.specifier)


@pytest.fixture(scope="module")
def entries() -> dict[tuple[str, str], list[str]]:
    """Map each pin in the file to the options that follow it, such as its ``--hash=`` ones."""
    text = (ROOT / "ci" / "build-requirements.txt").read_text(encoding="utf-8")
    lines = text.replace("\\\n", " ").splitlines()
    return {
        pin(requirement): options
        for requirement, *options in (
            line.split() for line in lines if line.strip() and not line.startswith("#")
        )
    }


def test_pins_the_build_system_requirements(entries: dict[tuple[str, str], list[str]]) -> None:
    requires = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["build-system"][
        "requires"
    ]
    assert sorted(entries) == sorted(pin(line) for line in requires)


def test_every_pin_has_a_hash(entries: dict[tuple[str, str], list[str]]) -> None:
    unhashed = [
        name
        for (name, _), options in entries.items()
        if not any(option.startswith("--hash=") for option in options)
    ]
    assert unhashed == []
