"""Tests that ``.github/dependabot.yml`` bumps the build packages in one PR of their own.

The build packages are the names in ``pyproject.toml``'s ``[build-system] requires``. The
``uv`` ``/`` entry must give them a group by name ahead of its other groups, and the ``pip``
``/ci`` entry must ignore them, since a ``/ci`` bump changes only
``ci/build-requirements.txt`` and fails the build. A build package added to ``requires`` fails
here until ``dependabot.yml`` names it in both places.
"""

import tomllib
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

# pytest, the test runner, requires packaging.
from packaging.requirements import Requirement

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
GROUP = "build-packages"


@pytest.fixture(scope="module")
def build_packages() -> list[str]:
    requires = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["build-system"][
        "requires"
    ]
    return sorted(Requirement(line).name for line in requires)


def update(ecosystem: str, directory: str) -> dict[str, Any]:
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    [entry] = [
        entry
        for entry in config["updates"]
        if entry["package-ecosystem"] == ecosystem and entry.get("directory") == directory
    ]
    return cast("dict[str, Any]", entry)


def test_the_root_entry_groups_the_build_packages_first(build_packages: list[str]) -> None:
    groups = update("uv", "/")["groups"]
    assert next(iter(groups)) == GROUP
    assert sorted(groups[GROUP]["patterns"]) == build_packages


def test_the_ci_entry_ignores_the_build_packages(build_packages: list[str]) -> None:
    ignored = [rule["dependency-name"] for rule in update("pip", "/ci")["ignore"]]
    assert sorted(ignored) == build_packages
