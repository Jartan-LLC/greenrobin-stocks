"""Tests for `ci/dist_shape.py`, the one distribution-shape check both release workflows run.

The script runs as the workflows run it, a subprocess given a directory. The
workflows are read as text: each runs the script once, and neither holds an
inline copy of the check.
"""

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest
from release_step import SDIST, WHEEL, WRONG_FILES
from workflow_text import step_script, workflow_lines

pytestmark = pytest.mark.unit

CI = Path(__file__).resolve().parents[2] / "ci"
SCRIPT = CI / "dist_shape.py"
PUBLISH = "publish-pypi.yml"
RELEASE = "release.yml"
USAGE = "usage: dist_shape.py DIRECTORY\n"

# The check publish-pypi.yml's build step ran inline before the script.
INLINE_BUILD_CHECK = """\
          shopt -s nullglob
          wheels=(dist/*-py3-none-any.whl)
          sdists=(dist/*.tar.gz)
          files=(dist/*)
          if [ "${#wheels[@]}" -ne 1 ] || [ "${#sdists[@]}" -ne 1 ] || [ "${#files[@]}" -ne 2 ]; then
            echo "::error::Expected one py3-none-any wheel and one sdist in dist/, found: ${files[*]}"
            exit 1
          fi
"""
_ARRAY_COUNT = re.compile(r"\$\{#\w+\[@\]\}")


def run(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 -- fixed interpreter and script, test-owned arguments
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


def dist(tmp_path: Path, *names: str) -> Path:
    """A ``dist`` directory under ``tmp_path`` holding synthetic files under these names."""
    directory = tmp_path / "dist"
    directory.mkdir()
    for name in names:
        (directory / name).write_bytes(f"synthetic {name}\n".encode())
    return directory


def refusal(*entries: str) -> str:
    found = " ".join(f"dist/{entry}" for entry in sorted(entries)) or "nothing"
    return f"::error::Expected one py3-none-any wheel and one sdist in dist/, found: {found}\n"


def inline_shape_checks(lines: list[str]) -> list[str]:
    """Return the workflow lines that check the distributions' shape themselves.

    A bash array count (``${#files[@]}``) or the check's error text outside
    ``ci/dist_shape.py`` is a copy of the check the script holds.
    """
    return [
        line
        for line in lines
        if _ARRAY_COUNT.search(line) or "Expected one py3-none-any wheel" in line
    ]


def test_one_wheel_and_one_sdist_pass_and_are_named(tmp_path: Path) -> None:
    dist(tmp_path, SDIST, WHEEL)
    result = run("dist", cwd=tmp_path)
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        f"wheel={WHEEL}\nsdist={SDIST}\n",
        "",
    )


@pytest.mark.parametrize(
    "files",
    [
        *WRONG_FILES,
        pytest.param((), id="empty"),
        pytest.param((WHEEL, SDIST, ".DS_Store"), id="a dot-file beside the pair"),
    ],
)
def test_any_other_set_of_files_is_refused(tmp_path: Path, files: tuple[str, ...]) -> None:
    dist(tmp_path, *files)
    result = run("dist", cwd=tmp_path)
    assert (result.returncode, result.stdout, result.stderr) == (1, "", refusal(*files))


def test_a_directory_beside_the_pair_is_refused(tmp_path: Path) -> None:
    (dist(tmp_path, WHEEL, SDIST) / "build").mkdir()
    result = run("dist", cwd=tmp_path)
    assert (result.returncode, result.stdout, result.stderr) == (
        1,
        "",
        refusal(WHEEL, SDIST, "build"),
    )


def test_a_trailing_slash_names_the_directory_once(tmp_path: Path) -> None:
    dist(tmp_path, WHEEL)
    result = run("dist/", cwd=tmp_path)
    assert (result.returncode, result.stderr) == (1, refusal(WHEEL))


@pytest.mark.parametrize("args", [(), ("dist", "assets")], ids=["none", "two"])
def test_bad_arguments_print_usage(tmp_path: Path, args: tuple[str, ...]) -> None:
    dist(tmp_path, WHEEL, SDIST)
    result = run(*args, cwd=tmp_path)
    assert (result.returncode, result.stdout, result.stderr) == (2, "", USAGE)


@pytest.mark.parametrize(
    ("name", "step", "line"),
    [
        (PUBLISH, "Build and check the distributions", "python ci/dist_shape.py dist"),
        (
            RELEASE,
            "Find the tag's published files",
            'python3 ci/dist_shape.py assets >>"$GITHUB_OUTPUT"',
        ),
    ],
)
def test_each_workflow_runs_the_script_once(name: str, step: str, line: str) -> None:
    code = [text.split("#", 1)[0].strip() for text in workflow_lines(name)]
    naming = [text for text in code if "ci/dist_shape.py" in text]
    assert [text for text in naming if not text.startswith("sparse-checkout:")] == [line]
    assert line in step_script(name, step).splitlines()


@pytest.mark.parametrize("name", [PUBLISH, RELEASE])
def test_no_workflow_checks_the_shape_inline(name: str) -> None:
    assert inline_shape_checks(workflow_lines(name)) == []


def test_an_inline_copy_of_the_check_is_found() -> None:
    text = "\n".join(workflow_lines(PUBLISH)) + "\n"
    anchor = "          python ci/dist_shape.py dist\n"
    assert text.count(anchor) == 1
    planted = text.replace(anchor, INLINE_BUILD_CHECK).splitlines()
    assert inline_shape_checks(planted) == [
        '          if [ "${#wheels[@]}" -ne 1 ] || [ "${#sdists[@]}" -ne 1 ] '
        '|| [ "${#files[@]}" -ne 2 ]; then',
        '            echo "::error::Expected one py3-none-any wheel and one sdist in dist/, '
        'found: ${files[*]}"',
    ]


@pytest.mark.parametrize("script", ["declared_version.py", "dist_shape.py"])
def test_the_script_imports_only_the_standard_library_and_no_other_ci_module(script: str) -> None:
    tree = ast.parse((CI / script).read_text(encoding="utf-8"))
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
