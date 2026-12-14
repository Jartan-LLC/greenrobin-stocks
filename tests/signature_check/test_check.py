"""The command end to end through its seams: fake git, and fake or real-child launchers.

Where a real child reads the surfaces, both are package sources the test writes: the
release's reaches the check as the tar the fake ``git archive`` returns, and the current
one stands in for the installed package.
"""

import io
import os
import tarfile
from pathlib import Path

import pytest

from tests.signature_check import check
from tests.signature_check.baseline import GitResult, Launcher, ReadFailure, launch_child
from tests.signature_check.check import main, run
from tests.signature_check.conftest import (
    ARCHIVE,
    FALSE,
    INSIDE,
    SHALLOW,
    SOURCE_BODY,
    TAGS,
    TRUE,
    FakeGit,
    method,
    param,
    surface,
    tar_of,
    write_source,
)
from tests.signature_check.records import Surface

pytestmark = pytest.mark.unit


def package_tar() -> bytes:
    """A tar holding an empty ``src/greenrobin_stocks`` package, for a fake launcher."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        archive.addfile(tarfile.TarInfo("src/greenrobin_stocks/__init__.py"), io.BytesIO())
    return buffer.getvalue()


PACKAGE_TAR = package_tar()
CURRENT = surface(version="4.1.0", methods=(method("Client", "get", param("symbol")),))


def git_with(tags: bytes = b"", archive: bytes | None = None, *, shallow: bool = False) -> FakeGit:
    answers: dict[tuple[str, ...], GitResult | Exception] = {
        INSIDE: TRUE,
        SHALLOW: TRUE if shallow else FALSE,
        TAGS: GitResult(0, tags, ""),
    }
    if archive is not None:
        answers[ARCHIVE] = GitResult(0, archive, "")
    return FakeGit(answers)


def launching(current: Surface, released: Surface | None = None) -> Launcher:
    def launch(source: Path | None) -> Surface:
        if source is None:
            return current
        assert released is not None
        return released

    return launch


class Streams:
    def __init__(self) -> None:
        self.out = io.StringIO()
        self.err = io.StringIO()


def run_check(git: FakeGit, launch: Launcher, *, ci: bool = False) -> tuple[int, str, str]:
    streams = Streams()
    status = run(Path("/made/up"), ci=ci, git=git, launch=launch, out=streams.out, err=streams.err)
    return status, streams.out.getvalue(), streams.err.getvalue()


def test_no_release_passes_on_stdout() -> None:
    status, out, err = run_check(git_with(b"v4.0.0rc1\n"), launching(CURRENT))

    assert (status, out, err) == (
        0,
        "signature check: no baseline, nothing compared: "
        "no final v* tag of 4.0.0 or later is reachable from HEAD\n",
        "",
    )


def test_a_pass_against_the_release_goes_to_stdout() -> None:
    status, out, err = run_check(git_with(b"v4.0.0\n", PACKAGE_TAR), launching(CURRENT, CURRENT))

    assert (status, err) == (0, "")
    assert (
        out == "signature check: no breaking signature change against v4.0.0 (__version__ 4.1.0)\n"
    )


def test_a_breaking_change_goes_to_stderr_and_fails() -> None:
    released = surface(methods=(method("Client", "get", param("symbol")), method("Client", "gone")))

    status, out, err = run_check(git_with(b"v4.0.0\n", PACKAGE_TAR), launching(CURRENT, released))

    assert (status, out) == (1, "")
    assert err.startswith("signature check failed: 1 breaking change(s) against v4.0.0")
    assert "  Client.gone removed (against v4.0.0, __version__ 4.1.0:" in err


def test_outside_ci_a_shallow_clone_passes_naming_why_nothing_was_compared() -> None:
    status, out, err = run_check(git_with(shallow=True), launching(CURRENT))

    assert (status, err) == (0, "")
    assert out.startswith(
        "signature check: no baseline, nothing compared: the checkout is a shallow"
    )
    assert "a full clone with its tags" in out


def test_in_ci_a_shallow_clone_fails() -> None:
    status, out, err = run_check(git_with(shallow=True), launching(CURRENT), ci=True)

    assert (status, out) == (1, "")
    assert err.startswith("signature check failed: the checkout is a shallow clone")


def test_a_current_read_failure_fails_before_git_is_read() -> None:
    git = git_with()

    def launch(source: Path | None) -> Surface:
        raise ReadFailure("the surface child exited with status 1: ImportError: x")

    status, out, err = run_check(git, launch)

    assert (status, out) == (1, "")
    assert err == (
        "signature check failed: can't read the current surface: the surface child exited "
        "with status 1: ImportError: x\n"
    )
    assert git.calls == []


@pytest.mark.parametrize("ci", [False, True])
@pytest.mark.parametrize("state", ["no-release", "release", "shallow"])
def test_an_invalid_declared_version_fails_in_every_git_state(state: str, ci: bool) -> None:
    git = {
        "no-release": git_with(),
        "release": git_with(b"v4.0.0\n", PACKAGE_TAR),
        "shallow": git_with(shallow=True),
    }[state]

    status, out, err = run_check(git, launching(surface(version="latest"), CURRENT), ci=ci)

    assert (status, out) == (1, "")
    assert err == (
        "signature check failed: __version__ 'latest' is neither a PEP 440 nor a SemVer version\n"
    )
    assert git.calls == []


@pytest.mark.parametrize("ci", [False, True])
def test_a_found_tag_that_can_t_be_read_fails_in_both_modes(ci: bool) -> None:
    status, out, err = run_check(git_with(b"v4.0.0\n", b"not a tar"), launching(CURRENT), ci=ci)

    assert (status, out) == (1, "")
    assert err.startswith("signature check failed: can't read the release v4.0.0: can't extract")


def real_child(current_source: Path) -> Launcher:
    def launch(source: Path | None) -> Surface:
        return launch_child(current_source if source is None else source)

    return launch


def test_the_release_is_read_from_the_tags_source_by_the_real_child(tmp_path: Path) -> None:
    released = write_source(
        tmp_path / "release",
        SOURCE_BODY.replace(
            "class AsyncClient:",
            "    def get_news(self) -> None:\n        pass\n\n\nclass AsyncClient:",
        ),
    )
    current = write_source(tmp_path / "current", SOURCE_BODY.replace('"4.0.0"', '"4.1.0"'))

    status, out, err = run_check(git_with(b"v4.0.0\n", tar_of(released)), real_child(current))

    assert (status, out) == (1, "")
    assert err.splitlines()[1:] == [
        "  Client.get_news removed (against v4.0.0, __version__ 4.1.0: restore the signature, "
        "or set __version__ to 5.0.0)"
    ]


def test_a_client_method_made_a_coroutine_fails_through_the_real_child(tmp_path: Path) -> None:
    released = write_source(tmp_path / "release")
    body = SOURCE_BODY.replace('"4.0.0"', '"4.1.0"').replace(
        "    def get_thing", "    async def get_thing"
    )
    assert body.count("async def get_thing") == 2
    current = write_source(tmp_path / "current", body)

    status, out, err = run_check(git_with(b"v4.0.0\n", tar_of(released)), real_child(current))

    assert (status, out) == (1, "")
    assert err.splitlines()[1:] == [
        "  Client.get_thing: made a coroutine (against v4.0.0, __version__ 4.1.0: restore the "
        "signature, or set __version__ to 5.0.0)"
    ]


def test_the_same_source_at_the_tag_passes_through_the_real_child(tmp_path: Path) -> None:
    released = write_source(tmp_path / "release")
    current = write_source(tmp_path / "current", SOURCE_BODY.replace('"4.0.0"', '"4.0.1"'))

    status, out, err = run_check(git_with(b"v4.0.0\n", tar_of(released)), real_child(current))

    assert (status, err) == (0, "")
    assert "against v4.0.0" in out


def test_a_run_leaves_the_environment_as_it_found_it() -> None:
    before = dict(os.environ)

    run_check(git_with(b"v4.0.0\n", PACKAGE_TAR), launching(CURRENT, CURRENT))

    assert dict(os.environ) == before


@pytest.mark.parametrize(("argv", "ci"), [([], False), (["--ci"], True)])
def test_main_runs_on_the_current_directory_with_ci_only_when_asked(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], ci: bool
) -> None:
    calls: list[tuple[Path, bool]] = []

    def fake_run(root: Path, *, ci: bool) -> int:
        calls.append((root, ci))
        return 7

    monkeypatch.setattr(check, "run", fake_run)

    assert main(argv) == 7
    assert calls == [(Path.cwd(), ci)]


@pytest.mark.parametrize("argv", [["--tag", "v4.0.0"], ["v4.0.0"]])
def test_main_refuses_anything_but_ci(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(argv)

    assert raised.value.code == 2
