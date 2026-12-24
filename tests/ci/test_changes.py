"""Tests for `ci/changes.py`, which decides which of `ci.yml`'s gated jobs run.

A path the script wrongly skips passes CI green; these tests are what catch it.
The script runs as the workflow runs it, a subprocess: the path table gives it
the changed paths, and the git tests run it in a throwaway repository.
"""

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[2] / "ci" / "changes.py"

NONE = ""
DEVCONTAINER = "devcontainer=true\n"
PYTHON = "python=true\n"
BOTH = DEVCONTAINER + PYTHON

# The git tests must not see the repository the suite runs in, which GIT_DIR or
# GIT_INDEX_FILE point at inside a git hook, nor the user's config.
GIT_ENV = {
    **{name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


def run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    # git looks no higher than cwd for a repository, so a test run in a
    # directory that is no repository finds none.
    env = GIT_ENV if cwd is None else GIT_ENV | {"GIT_CEILING_DIRECTORIES": str(cwd.parent)}
    return subprocess.run(  # noqa: S603 -- fixed interpreter and script, test-owned arguments
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
        env=env,
    )


# One row per path class `docs/scaffold.md`'s CI section names, and each of the
# dev container job's build inputs.
PATHS = [
    pytest.param([".claude/settings.json"], NONE, id=".claude/"),
    pytest.param(["tests/.claude/notes.md"], PYTHON, id=".claude/ not at the root"),
    pytest.param([".pre-commit-config.yaml"], NONE, id=".pre-commit-config.yaml"),
    pytest.param(["docs/conf.py"], PYTHON, id="docs/"),
    pytest.param(["docs/reference.md"], PYTHON, id="docs page"),
    pytest.param([".github/dependabot.yml"], PYTHON, id=".github/"),
    pytest.param([".github/workflows/release.yml"], PYTHON, id="other workflow"),
    pytest.param([".github/workflows/ci.yml"], BOTH, id="ci.yml"),
    pytest.param(["RELEASING.md"], PYTHON, id="root Markdown"),
    pytest.param(["examples/guide.md"], PYTHON, id="nested Markdown"),
    pytest.param(["src/app/__init__.py"], PYTHON, id="src/"),
    pytest.param(["tests/test_smoke.py"], PYTHON, id="tests/"),
    pytest.param(["pyproject.toml"], PYTHON, id="pyproject.toml"),
    pytest.param(["conftest.py"], PYTHON, id="conftest.py"),
    pytest.param([".python-version"], PYTHON, id=".python-version"),
    pytest.param(["LICENSE"], PYTHON, id="LICENSE"),
    pytest.param(["ci/changes.py"], PYTHON, id="ci/ script"),
    pytest.param(["ci/requirements.txt"], BOTH, id="ci/requirements.txt"),
    pytest.param(["ci/build-requirements.txt"], PYTHON, id="ci/build-requirements.txt"),
    pytest.param([".devcontainer/devcontainer.json"], BOTH, id=".devcontainer/"),
    pytest.param(["Makefile"], BOTH, id="Makefile"),
    pytest.param([".gitignore"], BOTH, id=".gitignore"),
    pytest.param([".claude/x.md", ".pre-commit-config.yaml"], NONE, id="only skippable"),
    pytest.param([".claude/x.md", "docs/index.md"], PYTHON, id="one Python input"),
    pytest.param([".claude/x.md", "Makefile"], BOTH, id="one dev container input"),
    pytest.param([], PYTHON, id="empty diff"),
]


@pytest.mark.parametrize(("paths", "expected"), PATHS)
def test_changed_paths_set_the_outputs(paths: list[str], expected: str) -> None:
    result = run("--paths", *paths)
    assert result.returncode == 0
    assert result.stdout == expected


def files_the_tests_name() -> list[str]:
    """Return the repository files the tests under ``tests/`` name, relative to the root.

    A test names a repository file as ``Path(__file__).parents[N]``, with or without
    ``.resolve()``, or as a module-level name bound to one, then the path's parts as string
    literals, each after a ``/``. A path built any other way, such as from a name another
    module defines or a part held in a variable, or a file a script under test reads,
    escapes this scan.
    """
    root = Path(__file__).resolve().parents[2]
    paths: set[str] = set()
    for test in (root / "tests").rglob("*.py"):
        tree = ast.parse(test.read_text(encoding="utf-8"))
        names: dict[str, Path] = {}
        for statement in tree.body:
            match statement:
                case (
                    ast.Assign(targets=[ast.Name(id=name)], value=value)
                    | ast.AnnAssign(target=ast.Name(id=name), value=ast.expr() as value)
                ):
                    if (path := repository_path(value, test, names)) is not None:
                        names[name] = path
                case _:
                    pass
        for node in ast.walk(tree):
            if not isinstance(node, ast.expr):
                continue
            path = repository_path(node, test, names)
            if path is not None and path.is_relative_to(root):
                paths.add(path.relative_to(root).as_posix())
    return sorted(paths)


def repository_path(node: ast.expr, test: Path, names: dict[str, Path]) -> Path | None:
    """Return the path ``node`` builds by joining literal parts to an `anchor` or a ``names`` entry.

    Returns None when ``node`` is not built that way.
    """
    parts: list[str] = []
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        match node.right:
            case ast.Constant(value=str(part)):
                parts.append(part)
            case _:
                return None
        node = node.left
    base = names.get(node.id) if isinstance(node, ast.Name) else anchor(node, test)
    return None if base is None else base.joinpath(*reversed(parts))


def anchor(node: ast.expr, test: Path) -> Path | None:
    """Return ``test``'s ``parents[N]`` if ``node`` is ``Path(__file__).parents[N]``, else None.

    ``Path(__file__).resolve().parents[N]`` counts too.
    """
    match node:
        case ast.Subscript(
            value=ast.Attribute(
                value=ast.Call(func=ast.Name(id="Path"), args=[ast.Name(id="__file__")])
                | ast.Call(
                    func=ast.Attribute(
                        value=ast.Call(func=ast.Name(id="Path"), args=[ast.Name(id="__file__")]),
                        attr="resolve",
                    ),
                    args=[],
                ),
                attr="parents",
            ),
            slice=ast.Constant(value=int(depth)),
        ):
            return test.resolve().parents[depth]
        case _:
            return None


def test_a_change_to_a_file_a_test_reads_runs_the_python_jobs() -> None:
    # GIVEN the files the tests name, which include this file's SCRIPT and a file
    # named through a module-level name, so a scan that finds nothing fails here
    paths = files_the_tests_name()
    assert "ci/changes.py" in paths
    assert "uv.lock" in paths
    # THEN changing any one of them runs the tests that read it
    skipped = [path for path in paths if PYTHON not in run("--paths", path).stdout]
    assert skipped == []


@pytest.mark.parametrize(
    ("event", "before"),
    [
        pytest.param("schedule", "", id="scheduled"),
        pytest.param("workflow_dispatch", "", id="manual"),
        pytest.param("merge_group", "", id="other event"),
    ],
)
def test_run_with_no_base_runs_every_gated_job(tmp_path: Path, event: str, before: str) -> None:
    # tmp_path is no repository, so a git call would fail the run.
    result = run(event, before, cwd=tmp_path)
    assert result.returncode == 0
    assert result.stdout == BOTH


def git(repo: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603 -- git with test-owned arguments
        ["git", *args],  # noqa: S607 -- the git on PATH, as the workflow uses
        cwd=repo,
        env=GIT_ENV,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def commit(repo: Path, *paths: str) -> str:
    for path in paths:
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"{path}\n")
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "--allow-empty", "--message", "change")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "--quiet", "--initial-branch", "main")
    commit(tmp_path, "README.md")
    return tmp_path


def test_pull_request_diffs_from_the_merge_commits_first_parent(repo: Path) -> None:
    # GIVEN a merge commit whose first parent, the base branch, has moved on
    # with a dev container change the pull request doesn't make
    git(repo, "switch", "--quiet", "--create", "feature")
    commit(repo, "src/app/__init__.py")
    git(repo, "switch", "--quiet", "main")
    commit(repo, ".devcontainer/devcontainer.json")
    git(repo, "merge", "--quiet", "--no-ff", "--no-edit", "feature")
    # THEN only the pull request's own change counts
    assert run("pull_request", "", cwd=repo).stdout == PYTHON


def test_push_diffs_from_the_previous_tip(repo: Path) -> None:
    # GIVEN a push of two commits, the last of them skippable
    before = git(repo, "rev-parse", "HEAD")
    commit(repo, "src/app/__init__.py")
    commit(repo, ".claude/settings.json")
    # THEN both commits count
    assert run("push", before, cwd=repo).stdout == PYTHON


def test_push_of_skippable_paths_only_skips_every_gated_job(repo: Path) -> None:
    before = git(repo, "rev-parse", "HEAD")
    commit(repo, ".claude/settings.json")
    assert run("push", before, cwd=repo).stdout == NONE


@pytest.mark.parametrize(
    "before",
    [
        pytest.param("0" * 40, id="new branch"),
        pytest.param("1" * 40, id="force push, previous tip not fetched"),
        pytest.param("", id="empty"),
    ],
)
def test_push_with_no_previous_tip_runs_every_gated_job(repo: Path, before: str) -> None:
    commit(repo, ".claude/settings.json")
    assert run("push", before, cwd=repo).stdout == BOTH


def test_rename_counts_the_old_path(repo: Path) -> None:
    # GIVEN a file moved out of .devcontainer/ into a skipped path
    commit(repo, ".devcontainer/notes.md")
    before = git(repo, "rev-parse", "HEAD")
    (repo / ".claude").mkdir()
    git(repo, "mv", ".devcontainer/notes.md", ".claude/notes.md")
    commit(repo)
    # THEN every gated job runs, as for any change under .devcontainer/
    assert run("push", before, cwd=repo).stdout == BOTH


def test_git_failure_fails_with_nothing_printed(repo: Path) -> None:
    # GIVEN a checkout without HEAD's parent, as a too-shallow fetch leaves it
    result = run("pull_request", cwd=repo)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "git diff --no-renames --name-only 'HEAD^1' HEAD exited" in result.stderr


@pytest.mark.parametrize("args", [[], ["push", "abc", "extra"], ["--help"]])
def test_bad_arguments_exit_2_with_usage(args: list[str]) -> None:
    result = run(*args)
    assert result.returncode == 2
    assert result.stderr == (
        "usage: changes.py EVENT [BEFORE]\n       changes.py --paths [PATH ...]\n"
    )
    assert result.stdout == ""
