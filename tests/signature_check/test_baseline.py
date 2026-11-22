"""Finding and reading the release baseline through a fake git runner and a fake launcher.

No git history is read: the fake runner answers each git command with a recorded result, and
its ``git archive`` output is a tar the test builds. ``tempfile.tempdir`` points at an empty
directory under ``tmp_path``, so each test sees what the reading leaves behind there.
"""

import io
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import pytest

from tests.signature_check import baseline
from tests.signature_check.baseline import (
    BaselineError,
    GitResult,
    NoBaseline,
    ReadFailure,
    find_and_read_release,
    git_runner,
    launch_child,
    read_current,
)
from tests.signature_check.conftest import (
    ARCHIVE,
    FALSE,
    INSIDE,
    SHALLOW,
    TAGS,
    TRUE,
    FakeGit,
    surface,
    tar_of,
    write_source,
)
from tests.signature_check.records import Surface, surface_to_json
from tests.signature_check.rule import Release

pytestmark = pytest.mark.unit

RELEASED = surface(version="4.0.0")


class FakeLauncher:
    def __init__(self, read: Surface | Exception = RELEASED) -> None:
        self.read = read
        self.seen: list[tuple[Path | None, list[str]]] = []

    def __call__(self, source: Path | None) -> Surface:
        listed = (
            sorted(p.relative_to(source).as_posix() for p in source.rglob("*")) if source else []
        )
        self.seen.append((source, listed))
        if isinstance(self.read, Exception):
            raise self.read
        return self.read


@pytest.fixture
def temporary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "tmp"
    directory.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(directory))
    return directory


def full_history(tags: bytes, archive: GitResult | Exception | None = None) -> FakeGit:
    answers: dict[tuple[str, ...], GitResult | Exception] = {
        INSIDE: TRUE,
        SHALLOW: FALSE,
        TAGS: GitResult(0, tags, ""),
    }
    if archive is not None:
        answers[ARCHIVE] = archive
    return FakeGit(answers)


def released_tar(tmp_path: Path) -> GitResult:
    return GitResult(0, tar_of(write_source(tmp_path / "release")), "")


# The states where the tags can't be listed: a pass with the reason outside CI, a failure in CI.

UNLISTABLE = [
    pytest.param(
        {INSIDE: FileNotFoundError(2, "No such file", "git")}, "git was not found", id="no-git"
    ),
    pytest.param(
        {INSIDE: GitResult(128, b"", "fatal: not a git repository")},
        "not a git checkout (fatal: not a git repository)",
        id="not-a-checkout",
    ),
    pytest.param({INSIDE: TRUE, SHALLOW: TRUE}, "the checkout is a shallow clone", id="shallow"),
    pytest.param(
        {INSIDE: TRUE, SHALLOW: GitResult(129, b"", "error: unknown option")},
        "can't tell whether the clone is shallow: error: unknown option",
        id="shallow-unknown",
    ),
    pytest.param(
        {INSIDE: TRUE, SHALLOW: FALSE, TAGS: GitResult(128, b"", "fatal: bad object HEAD")},
        "can't list the tags: fatal: bad object HEAD",
        id="listing-fails",
    ),
]


@pytest.mark.parametrize(("answers", "reason"), UNLISTABLE)
def test_outside_ci_unlistable_tags_pass_with_the_reason_and_the_remedy(
    answers: dict[tuple[str, ...], GitResult | Exception], reason: str
) -> None:
    found = find_and_read_release(FakeGit(answers), FakeLauncher(), ci=False)

    assert isinstance(found, NoBaseline)
    assert found.reason.startswith(reason)
    assert found.reason.endswith(
        "; a full clone with its tags (git fetch --unshallow --tags) gives one"
    )


@pytest.mark.parametrize(("answers", "reason"), UNLISTABLE)
def test_in_ci_unlistable_tags_fail_with_the_reason(
    answers: dict[tuple[str, ...], GitResult | Exception], reason: str
) -> None:
    with pytest.raises(BaselineError, match="CI needs the full history with every tag") as raised:
        find_and_read_release(FakeGit(answers), FakeLauncher(), ci=True)

    assert str(raised.value).startswith(reason)


def test_a_work_tree_answer_other_than_true_is_not_a_checkout() -> None:
    found = find_and_read_release(FakeGit({INSIDE: FALSE}), FakeLauncher(), ci=False)

    assert isinstance(found, NoBaseline)
    assert found.reason.startswith("not a git checkout (outside the work tree)")


@pytest.mark.parametrize("ci", [False, True])
@pytest.mark.parametrize(
    "tags", [b"v4.0.0-rc.1\nvnext\nv4.0.0.dev1\n", b"v3.4.0\nv3.4.16\n"], ids=["no-final", "3.x"]
)
def test_a_full_history_with_no_final_tag_from_4_0_0_is_no_baseline_in_both_modes(
    ci: bool, tags: bytes
) -> None:
    git = full_history(tags)
    launcher = FakeLauncher()

    assert find_and_read_release(git, launcher, ci=ci) == NoBaseline(
        "no final v* tag of 4.0.0 or later is reachable from HEAD"
    )
    assert git.calls == [INSIDE, SHALLOW, TAGS]
    assert launcher.seen == []


@pytest.mark.parametrize("ci", [False, True])
def test_the_last_release_is_read_from_its_extracted_source(
    tmp_path: Path, temporary: Path, ci: bool
) -> None:
    git = full_history(b"v3.9.0\nv4.0.0\nv4.0.1rc1\n", released_tar(tmp_path))
    launcher = FakeLauncher()

    found = find_and_read_release(git, launcher, ci=ci)

    assert isinstance(found, Release)
    assert (found.tag, found.version.key, found.surface) == ("v4.0.0", (0, (4,), -1), RELEASED)
    assert git.calls == [INSIDE, SHALLOW, TAGS, ARCHIVE]
    [(source, listed)] = launcher.seen
    assert source is not None
    assert source.name == "src"
    assert source.parent.parent == temporary
    assert "greenrobin_stocks/__init__.py" in listed
    assert list(temporary.iterdir()) == []


def escaping_tar() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name in ("src/greenrobin_stocks/__init__.py", "../escape.txt"):
            info = tarfile.TarInfo(name)
            info.size = 2
            archive.addfile(info, io.BytesIO(b"x\n"))
    return buffer.getvalue()


UNREADABLE = [
    pytest.param(
        GitResult(128, b"", "fatal: not a valid object name"),
        "can't read the release v4.0.0: git archive exited with status 128: fatal: not a valid",
        id="archive-fails",
    ),
    pytest.param(
        FileNotFoundError(2, "No such file", "git"),
        "can't read the release v4.0.0: git was not found",
        id="git-gone",
    ),
    pytest.param(
        GitResult(0, escaping_tar(), ""),
        "can't read the release v4.0.0: can't extract its src/: OutsideDestinationError",
        id="escaping-member",
    ),
    pytest.param(
        GitResult(0, b"not a tar", ""),
        "can't read the release v4.0.0: can't extract its src/: ReadError",
        id="not-a-tar",
    ),
]


@pytest.mark.parametrize("ci", [False, True])
@pytest.mark.parametrize(("archive", "named"), UNREADABLE)
def test_a_tag_whose_source_can_t_be_extracted_fails_naming_the_tag_and_reason(
    tmp_path: Path, temporary: Path, archive: GitResult | Exception, named: str, ci: bool
) -> None:
    launcher = FakeLauncher()

    with pytest.raises(ReadFailure) as raised:
        find_and_read_release(full_history(b"v4.0.0\n", archive), launcher, ci=ci)

    assert str(raised.value).startswith(named)
    assert launcher.seen == []
    assert list(temporary.iterdir()) == []
    assert not (tmp_path / "escape.txt").exists()
    assert not (temporary.parent / "escape.txt").exists()


def test_a_python_without_tarfile_filters_fails_saying_which_python_has_them(
    tmp_path: Path, temporary: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(tarfile, "data_filter")
    launcher = FakeLauncher()

    with pytest.raises(
        ReadFailure,
        match=r"^can't read the release v4\.0\.0: can't extract its src/: .*Python 3\.11\.4 or later",
    ):
        find_and_read_release(full_history(b"v4.0.0\n", released_tar(tmp_path)), launcher, ci=True)

    assert launcher.seen == []
    assert list(temporary.iterdir()) == []


@pytest.mark.parametrize("ci", [False, True])
def test_a_tag_without_the_package_source_fails(tmp_path: Path, temporary: Path, ci: bool) -> None:
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "README").write_text("x", encoding="utf-8")
    git = full_history(b"v4.0.0\n", GitResult(0, tar_of(tmp_path / "other"), ""))

    with pytest.raises(
        ReadFailure, match=r"^can't read the release v4\.0\.0: its tree holds no src/"
    ):
        find_and_read_release(git, FakeLauncher(), ci=ci)

    assert list(temporary.iterdir()) == []


@pytest.mark.parametrize("ci", [False, True])
def test_a_tag_whose_surface_can_t_be_read_fails_and_removes_its_directory(
    tmp_path: Path, temporary: Path, ci: bool
) -> None:
    git = full_history(b"v4.0.0\n", released_tar(tmp_path))
    launcher = FakeLauncher(ReadFailure("the surface child exited with status 1: ImportError: x"))

    with pytest.raises(
        ReadFailure,
        match=r"^can't read the release v4\.0\.0: the surface child exited with status 1",
    ):
        find_and_read_release(git, launcher, ci=ci)

    assert len(launcher.seen) == 1
    assert list(temporary.iterdir()) == []


def test_the_current_surface_is_read_from_the_installed_package() -> None:
    launcher = FakeLauncher()

    assert read_current(launcher) == RELEASED
    assert launcher.seen == [(None, [])]


def test_a_current_read_failure_is_named_as_the_current_surface() -> None:
    with pytest.raises(ReadFailure, match=r"^can't read the current surface: boom$"):
        read_current(FakeLauncher(ReadFailure("boom")))


# The default git runner and launcher, with subprocess.run recording instead of running.


class FakeRun:
    def __init__(self, result: "subprocess.CompletedProcess[object]") -> None:
        self.result = result
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, argv: list[str], **kwargs: object) -> "subprocess.CompletedProcess[object]":
        self.calls.append((argv, kwargs))
        return self.result


def test_the_git_runner_runs_git_in_the_checkout_with_no_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeRun(subprocess.CompletedProcess([], 1, b"out", b" fatal: x \n"))
    monkeypatch.setattr(subprocess, "run", fake)

    result = git_runner(tmp_path)(["tag", "--merged", "HEAD"])

    assert result == GitResult(1, b"out", "fatal: x")
    assert fake.calls == [
        (
            ["git", "tag", "--merged", "HEAD"],
            {"cwd": tmp_path, "capture_output": True, "check": False},
        )
    ]


@pytest.mark.parametrize("source", [None, Path("/made/up/src")])
def test_the_launcher_runs_this_interpreter_on_the_child_from_the_tests_root(
    monkeypatch: pytest.MonkeyPatch, source: Path | None
) -> None:
    fake = FakeRun(subprocess.CompletedProcess([], 0, surface_to_json(RELEASED), ""))
    monkeypatch.setattr(subprocess, "run", fake)

    assert launch_child(source) == RELEASED

    tests_root = Path(baseline.__file__).resolve().parents[2]
    assert (tests_root / "tests" / "signature_check" / "child.py").is_file()
    assert fake.calls == [
        (
            [
                sys.executable,
                "-m",
                "tests.signature_check.child",
                *([str(source)] if source else []),
            ],
            {
                "cwd": tests_root,
                "capture_output": True,
                "encoding": "utf-8",
                "errors": "replace",
                "check": False,
            },
        )
    ]


@pytest.mark.parametrize(
    ("result", "named"),
    [
        (
            subprocess.CompletedProcess([], 1, "", "ImportError: nope\n"),
            "^the surface child exited with status 1: ImportError: nope$",
        ),
        (
            subprocess.CompletedProcess([], 0, "[]", ""),
            "^the surface child wrote no surface: surface: expected an object",
        ),
        (
            subprocess.CompletedProcess(
                [],
                0,
                surface_to_json(
                    surface(problems=("Client.get: parameter s: default has no stable text: v",))
                ),
                "",
            ),
            "^values with no stable text, which would compare equal whatever they are: Client.get: parameter s: default",
        ),
    ],
)
def test_the_launcher_refuses_a_failed_child_a_non_surface_and_a_blocking_problem(
    monkeypatch: pytest.MonkeyPatch, result: "subprocess.CompletedProcess[object]", named: str
) -> None:
    monkeypatch.setattr(subprocess, "run", FakeRun(result))

    with pytest.raises(ReadFailure, match=named):
        launch_child(None)


def test_the_launcher_passes_an_annotation_only_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    read = surface(problems=("Oops.__init__: parameter s: annotation has no stable text: c",))
    monkeypatch.setattr(
        subprocess, "run", FakeRun(subprocess.CompletedProcess([], 0, surface_to_json(read), ""))
    )

    assert launch_child(None) == read
