"""Tests for `publish-pypi.yml`'s build checks: build packages, dist shape and installed version.

Each test runs a build-job step as the runner runs it, with ``bash -e``, and stubs first on
``PATH``: a ``uv`` whose ``build`` logs its arguments, writes the ``.gitignore`` that
``uv build`` writes into ``dist/`` and copies fixture files there, and whose ``venv`` makes an
interpreter that reports a given installed version, and a ``python`` that passes ``twine check``
and runs everything else on the real interpreter, which has ``packaging``. The working directory
holds ``ci/dist_shape.py``, which the build step runs. Nothing is built or installed. One test
instead reads the build step's ``uv build`` line and compares it with the reproducible-build
check's.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from release_step import SDIST, SHAPE_CHECK, WHEEL, WRONG_FILES, artifact, posix_shell
from workflow_text import step_script

from tests.reproducible_build import check

pytestmark = [pytest.mark.unit, posix_shell]

PUBLISH = "publish-pypi.yml"

UV = r"""#!/usr/bin/env bash
case "$1" in
    build)
        printf '%s\n' "$*" >>"$UV_LOG"
        mkdir -p dist
        printf '*' >dist/.gitignore  # as uv build writes one into its output directory
        cp "$ARTIFACT"/* dist/
        ;;
    venv)
        for venv; do :; done
        mkdir -p "$venv/bin"
        printf '#!/usr/bin/env bash\necho "$INSTALLED"\n' >"$venv/bin/python"
        chmod +x "$venv/bin/python"
        ;;
    pip) ;;
    *) echo "unexpected: uv $*" >&2; exit 2 ;;
esac
"""

PYTHON = r"""#!/usr/bin/env bash
if [ "$1 $2" = "-m twine" ]; then exit 0; fi
exec "$REAL_PYTHON" "$@"
"""


def run_step(
    tmp_path: Path, step: str, files: tuple[str, ...] = (WHEEL, SDIST), **env: str
) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("uv", UV), ("python", PYTHON)):
        (bin_dir / name).write_text(text, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    work = tmp_path / "work"
    (work / "ci").mkdir(parents=True)
    shutil.copy(SHAPE_CHECK, work / "ci" / SHAPE_CHECK.name)
    script = tmp_path / "step.sh"
    script.write_text(step_script(PUBLISH, step), encoding="utf-8")
    result = subprocess.run(  # noqa: S603 -- fixed interpreter, test-owned script
        ["bash", "-e", str(script)],  # noqa: S607 -- the runner's bash, as the step uses
        capture_output=True,
        text=True,
        check=False,
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "REAL_PYTHON": sys.executable,
            "ARTIFACT": str(artifact(tmp_path, *files)),
            "RUNNER_TEMP": str(tmp_path),
            "UV_LOG": str(tmp_path / "uv.log"),
            **env,
        },
        cwd=work,
    )
    assert "unexpected: uv" not in result.stderr
    return result


def test_the_build_passes_one_wheel_and_one_sdist(tmp_path: Path) -> None:
    result = run_step(tmp_path, "Build and check the distributions")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [f"wheel={WHEEL}", f"sdist={SDIST}"]


def test_the_build_installs_only_hash_pinned_build_packages(tmp_path: Path) -> None:
    result = run_step(tmp_path, "Build and check the distributions")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "uv.log").read_text(encoding="utf-8").splitlines() == [
        "build --build-constraints ci/build-requirements.txt --require-hashes"
    ]


def test_the_reproducible_build_check_builds_as_the_publish_build_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    [published] = [
        line.split()
        for line in step_script(PUBLISH, "Build and check the distributions").splitlines()
        if line.startswith("uv build ")
    ]
    seen: list[list[str]] = []

    def record(args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        seen.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(check.subprocess, "run", record)
    check.uv_build(Path(), Path("out"))
    [args] = seen
    # Only the check names its source tree and output directory.
    args.remove(".")
    at = args.index("--out-dir")
    assert args[at : at + 2] == ["--out-dir", "out"]
    del args[at : at + 2]
    assert args == published


@pytest.mark.parametrize("files", WRONG_FILES)
def test_the_build_refuses_a_wrong_set_of_files(tmp_path: Path, files: tuple[str, ...]) -> None:
    result = run_step(tmp_path, "Build and check the distributions", files)
    assert result.returncode == 1
    found = " ".join(sorted(f"dist/{f}" for f in files))
    assert result.stderr.splitlines() == [
        f"::error::Expected one py3-none-any wheel and one sdist in dist/, found: {found}"
    ]


@pytest.mark.parametrize(
    ("installed", "version"),
    [("4.0.0", "4.0.0"), ("4.0.0rc1", "4.0.0-rc.1")],
    ids=["release", "pre-release written two ways"],
)
def test_the_smoke_install_passes_the_declared_version(
    tmp_path: Path, installed: str, version: str
) -> None:
    result = run_step(tmp_path, "Smoke-install the wheel", INSTALLED=installed, VERSION=version)
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_smoke_install_refuses_another_version(tmp_path: Path) -> None:
    result = run_step(tmp_path, "Smoke-install the wheel", INSTALLED="4.0.0", VERSION="4.0.1")
    assert result.returncode == 1
    assert result.stdout.splitlines()[-1] == (
        "::error::Installed version 4.0.0 doesn't match __version__ 4.0.1"
    )
