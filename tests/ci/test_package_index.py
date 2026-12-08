"""Tests that the package configuration names no package index besides PyPI.

With no other index, every dependency resolves from PyPI (#54): an index named in
``pyproject.toml`` would make uv resolve from it, and ``uv.lock`` records the registry each
package was locked from. The planted cases mutate a copy of the real parsed configuration, so they
keep holding as later changes extend the file.
"""

import copy
import tomllib
from pathlib import Path
from typing import Any, cast

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
PYPI = "https://pypi.org/simple"
INDEX_SETTINGS = ("index-url", "extra-index-url", "find-links")


def read_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        return tomllib.load(file)


def index_settings(pyproject: dict[str, Any]) -> list[str]:
    """Name each setting in a parsed pyproject.toml that points uv at a package index."""
    uv = pyproject.get("tool", {}).get("uv", {})
    found = ["tool.uv.index"] if "index" in uv else []
    for table, prefix in ((uv, "tool.uv"), (uv.get("pip", {}), "tool.uv.pip")):
        found += [f"{prefix}.{key}" for key in INDEX_SETTINGS if key in table]
    for name, source in uv.get("sources", {}).items():
        entries = cast("list[Any]", source) if isinstance(source, list) else [source]
        if any("index" in entry for entry in entries):
            found.append(f"tool.uv.sources.{name}")
    return found


def lock_registries(lock: dict[str, Any]) -> set[str]:
    """Return the registry URLs a parsed uv.lock records as package sources."""
    sources = (package.get("source", {}) for package in lock.get("package", []))
    return {source["registry"] for source in sources if "registry" in source}


@pytest.fixture(scope="module")
def pyproject() -> dict[str, Any]:
    return read_toml(ROOT / "pyproject.toml")


@pytest.fixture(scope="module")
def lock() -> dict[str, Any]:
    return read_toml(ROOT / "uv.lock")


def test_pyproject_names_no_index(pyproject: dict[str, Any]) -> None:
    assert index_settings(pyproject) == []


def test_lock_records_only_pypi(lock: dict[str, Any]) -> None:
    assert lock_registries(lock) == {PYPI}


def planted_uv(pyproject: dict[str, Any], *path: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return a copy of the config and the (created) table at ``tool.uv.<path>`` in it."""
    planted = copy.deepcopy(pyproject)
    table = planted.setdefault("tool", {}).setdefault("uv", {})
    for key in path:
        table = table.setdefault(key, {})
    return planted, table


def test_flags_an_index_table(pyproject: dict[str, Any]) -> None:
    planted, uv = planted_uv(pyproject)
    uv["index"] = [{"name": "greenseed", "url": "https://example.test/simple"}]
    assert "tool.uv.index" in index_settings(planted)


@pytest.mark.parametrize("table", [(), ("pip",)], ids=["tool.uv", "tool.uv.pip"])
@pytest.mark.parametrize("key", INDEX_SETTINGS)
def test_flags_an_index_setting(
    pyproject: dict[str, Any], table: tuple[str, ...], key: str
) -> None:
    planted, settings = planted_uv(pyproject, *table)
    settings[key] = "https://example.test/simple"
    assert ".".join(("tool.uv", *table, key)) in index_settings(planted)


@pytest.mark.parametrize(
    "source",
    [
        pytest.param({"index": "greenseed"}, id="table"),
        pytest.param([{"git": "https://example.test/x.git"}, {"index": "greenseed"}], id="list"),
    ],
)
def test_flags_a_source_naming_an_index(pyproject: dict[str, Any], source: Any) -> None:
    planted, sources = planted_uv(pyproject, "sources")
    sources["planted-package"] = source
    assert "tool.uv.sources.planted-package" in index_settings(planted)


def test_ignores_a_source_naming_no_index(pyproject: dict[str, Any]) -> None:
    planted, sources = planted_uv(pyproject, "sources")
    sources["planted-package"] = {"git": "https://example.test/x.git"}
    assert index_settings(planted) == []


def test_flags_a_registry_other_than_pypi(lock: dict[str, Any]) -> None:
    planted = copy.deepcopy(lock)
    planted["package"].append(
        {"name": "planted", "source": {"registry": "https://example.test/simple"}}
    )
    assert lock_registries(planted) - {PYPI} == {"https://example.test/simple"}
