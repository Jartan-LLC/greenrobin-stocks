"""Tests for `ci/declared_version.py`, `publish-pypi.yml`'s version check.

The script runs as the build job runs it, a subprocess given the ref type and
name, from a directory holding ``src/greenrobin_stocks/__init__.py``.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

CI = Path(__file__).resolve().parents[2] / "ci"
SCRIPT = CI / "declared_version.py"
INIT = "src/greenrobin_stocks/__init__.py"


def run(tmp_path: Path, *args: str, init: str) -> subprocess.CompletedProcess[str]:
    package = tmp_path / "src" / "greenrobin_stocks"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(init, encoding="utf-8")
    return subprocess.run(  # noqa: S603 -- fixed interpreter and script, test-owned arguments
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
    )


def declares(version: str) -> str:
    return f'"""The package."""\n\n__version__ = "{version}"\n'


@pytest.mark.parametrize(
    ("ref_type", "ref_name", "version"),
    [
        pytest.param("tag", "v4.0.0", "4.0.0", id="tag matches"),
        pytest.param("tag", "v4.0.0rc1", "4.0.0rc1", id="pre-release tag matches"),
        pytest.param("tag", "v4.0.0-rc.1", "4.0.0-rc.1", id="semver tag matches as written"),
        pytest.param("branch", "main", "4.0.0rc1", id="branch: no tag check"),
        pytest.param("branch", "v9.9.9", "4.0.0", id="branch named like a tag: no tag check"),
    ],
)
def test_prints_the_declared_version(
    tmp_path: Path, ref_type: str, ref_name: str, version: str
) -> None:
    result = run(tmp_path, ref_type, ref_name, init=declares(version))
    assert (result.returncode, result.stdout, result.stderr) == (0, f"version={version}\n", "")


@pytest.mark.parametrize(
    ("tag", "version"),
    [
        pytest.param("v4.0.0-rc.1", "4.0.0rc1", id="semver tag, pep440 version"),
        pytest.param("v4.0.1", "4.0.0", id="other version"),
        pytest.param("4.0.0", "4.0.0", id="no v"),
    ],
)
def test_a_tag_that_isnt_v_and_the_version_fails(tmp_path: Path, tag: str, version: str) -> None:
    result = run(tmp_path, "tag", tag, init=declares(version))
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == [
        f"::error::Tag {tag} doesn't match __version__ '{version}' in {INIT}"
    ]


@pytest.mark.parametrize(
    "init",
    [
        pytest.param('"""The package."""\n', id="no __version__"),
        pytest.param("__version__ = make()\n", id="a call"),
        pytest.param("__version__ = 4\n", id="not a string"),
        pytest.param('def f():\n    __version__ = "4.0.0"\n', id="not at module level"),
    ],
)
@pytest.mark.parametrize("ref_type", ["tag", "branch"])
def test_no_string_literal_version_fails(tmp_path: Path, init: str, ref_type: str) -> None:
    result = run(tmp_path, ref_type, "v4.0.0", init=init)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == [f"::error::{INIT} has no string-literal __version__"]


@pytest.mark.parametrize(
    "args",
    [
        pytest.param((), id="none"),
        pytest.param(("tag",), id="one"),
        pytest.param(("tag", "v4.0.0", "extra"), id="three"),
        pytest.param(("", "v4.0.0"), id="empty ref type"),
        pytest.param(("Tag", "v4.0.0"), id="other ref type"),
    ],
)
def test_bad_arguments_print_usage(tmp_path: Path, args: tuple[str, ...]) -> None:
    result = run(tmp_path, *args, init=declares("4.0.0"))
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == "usage: declared_version.py tag|branch REF_NAME\n"


def test_the_script_parses_for_python_3_11() -> None:
    ast.parse(SCRIPT.read_text(encoding="utf-8"), filename=str(SCRIPT), feature_version=(3, 11))


def test_the_script_imports_no_other_ci_module() -> None:
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for n in ast.walk(tree)
        if isinstance(n, ast.Import)
        for alias in n.names
    }
    imported |= {
        n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module
    }
    assert imported <= set(sys.stdlib_module_names)
    assert not imported & {path.stem for path in CI.glob("*.py")}
