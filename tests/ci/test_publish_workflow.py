"""Tests for what `publish-pypi.yml` uploads, where to, and with which permissions.

No workflow runs here: each test reads the workflow as text. A tag push uploads
to PyPI from the ``pypi`` environment, a manual run to TestPyPI from
``testpypi``, both by trusted publishing, and only after the ``build`` job's
checks pass. Each upload job signs the files' PEP 740 attestations before it
uploads them, and nothing turns their upload off.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
import workflow_text
from workflow_text import (
    MissingSectionError,
    find_line,
    item_keys,
    job_block,
    job_permissions,
    job_steps,
    step_script,
    top_block,
    uses_lines,
    workflow_lines,
)

pytestmark = pytest.mark.unit

PUBLISH = "publish-pypi.yml"
ATTEST = "astral-sh/attest-action"
ATTEST_LINE = (
    "      - uses: astral-sh/attest-action@39b6ce43875c196a579e31635b11aa2a2036384a # v0.0.7"
)


def step_heads(block: list[str]) -> list[str]:
    """Each step's action without its pin, or else its name, or else its ``run:`` line."""
    heads: list[str] = []
    for line in block:
        if not line.startswith("      - "):
            continue
        key, _, value = line.removeprefix("      - ").partition(": ")
        heads.append({"uses": value.split("@")[0], "name": value}.get(key, f"{key}: {value}"))
    return heads


def test_runs_only_on_v_tags_and_manual_runs_without_inputs() -> None:
    assert top_block(PUBLISH, "on") == [
        "on:",
        "  push:",
        "    tags:",
        '      - "v*"',
        "  workflow_dispatch:",
    ]


def test_has_one_build_job_and_one_upload_job_per_index() -> None:
    lines = workflow_lines(PUBLISH)
    jobs = [
        line[2:-1] for line in lines[lines.index("jobs:") :] if re.fullmatch(r"  [\w-]+:", line)
    ]
    assert jobs == ["build", "publish-pypi", "publish-testpypi"]


def test_build_checks_the_version_before_building_and_smoke_installs_against_it() -> None:
    block = job_block(PUBLISH, "build")
    assert step_heads(block) == [
        "actions/checkout",
        "actions/setup-python",
        "astral-sh/setup-uv",
        "run: uv pip install -r ci/requirements.txt",
        "Read __version__ and check it against the tag",
        "Build and check the distributions",
        "Smoke-install the wheel",
        "actions/upload-artifact",
    ]
    version = block.index("      - name: Read __version__ and check it against the tag")
    assert block[version + 1 : version + 3] == [
        "        id: version",
        '        run: python ci/declared_version.py "$GITHUB_REF_TYPE" "$GITHUB_REF_NAME" >>"$GITHUB_OUTPUT"',
    ]
    setup_python = next(i for i, line in enumerate(block) if "actions/setup-python@" in line)
    assert block[setup_python + 1] == "        id: python"
    smoke = block.index("      - name: Smoke-install the wheel")
    assert block[smoke + 1 : smoke + 4] == [
        "        env:",
        "          VERSION: ${{ steps.version.outputs.version }}",
        "          PYTHON: ${{ steps.python.outputs.python-path }}",
    ]
    script = step_script(PUBLISH, "Smoke-install the wheel")
    assert 'uv venv --python "$PYTHON" "$smoke"' in script
    assert '"$installed" "$VERSION"' in script
    assert "GITHUB_REF_NAME" not in script
    assert "${{" not in script


def test_build_holds_no_publishing_permission() -> None:
    assert job_permissions(job_block(PUBLISH, "build")) == {"contents": "read"}


@dataclass(frozen=True)
class Upload:
    job: str
    condition: str
    environment: str
    step: str
    publish_url: str
    check_url: str
    other_index: str


PYPI = Upload(
    job="publish-pypi",
    condition="github.event_name == 'push'",
    environment="pypi",
    step="Upload to PyPI",
    publish_url="https://upload.pypi.org/legacy/",
    check_url="https://pypi.org/simple/",
    other_index="test.pypi.org",
)
TESTPYPI = Upload(
    job="publish-testpypi",
    condition="github.event_name == 'workflow_dispatch'",
    environment="testpypi",
    step="Upload to TestPyPI",
    publish_url="https://test.pypi.org/legacy/",
    check_url="https://test.pypi.org/simple/",
    other_index="//upload.pypi.org",
)
UPLOADS = [pytest.param(PYPI, id="pypi"), pytest.param(TESTPYPI, id="testpypi")]
UPLOAD_JOBS = {upload.job: upload for upload in (PYPI, TESTPYPI)}


def attested_steps(job: str) -> list[str]:
    """Return the step heads an upload job must have, in their order."""
    return [
        "actions/checkout",
        "astral-sh/setup-uv",
        "actions/download-artifact",
        ATTEST,
        UPLOAD_JOBS[job].step,
    ]


def steps_problem(job: str, heads: list[str]) -> str:
    """Return the problem line for an upload job whose step heads are ``heads``."""
    return f"{job}: steps are {heads}, not {attested_steps(job)}"


def attestation_problems(job: str) -> list[str]:
    """Return one line per way the upload job ``job`` could upload without attestations.

    The job must check out, set up uv, download the build, attest it with the
    pinned attest step (no keys of its own, so its defaults sign ``dist/*``) and
    only then upload. Nothing may turn the attestations' upload off: no ``env:``
    in the job, and no ``no-attestations`` setting anywhere in the workflow.
    """
    block = job_block(PUBLISH, job)
    problems: list[str] = []
    heads = step_heads(block)
    if heads != attested_steps(job):
        problems.append(steps_problem(job, heads))
    for step in job_steps(block):
        if f"uses: {ATTEST}@" not in step[0]:
            continue
        if not workflow_text._PINNED.match(step[0]):
            problems.append(f"{job}: the attest step isn't pinned to a commit: {step[0].strip()}")
        if keys := item_keys(step, 0):
            problems.append(f"{job}: the attest step has keys of its own: {keys}")
    if any(line.strip().startswith("env:") for line in block):
        problems.append(f"{job}: has an env: block")
    if re.search(r"no[-_]attestations", "\n".join(workflow_lines(PUBLISH)), re.IGNORECASE):
        problems.append(f"{PUBLISH}: turns the attestations' upload off")
    return problems


@pytest.mark.parametrize("upload", UPLOADS)
def test_each_upload_job_uploads_the_build_to_its_own_index_only(upload: Upload) -> None:
    block = job_block(PUBLISH, upload.job)
    assert "    needs: build" in block
    assert [line for line in block if line.startswith("    if:")] == [f"    if: {upload.condition}"]
    assert [line for line in block if line.startswith("    environment:")] == [
        f"    environment: {upload.environment}"
    ]
    assert job_permissions(block) == {"contents": "read", "id-token": "write"}
    assert attestation_problems(upload.job) == []
    assert (
        f"        run: uv publish --trusted-publishing always --publish-url {upload.publish_url}"
        f" --check-url {upload.check_url} dist/*"
    ) in block
    text = "\n".join(block)
    assert upload.other_index not in text
    for anything_else in (
        "always()",
        "cancelled()",
        "||",
        "setup-python",
        "pyproject.toml",
        "env:",
    ):
        assert anything_else not in text


@pytest.mark.parametrize("job", ["publish-pypi", "publish-testpypi"])
def test_each_upload_job_checks_out_only_uvs_pin(job: str) -> None:
    block = job_block(PUBLISH, job)
    checkout = block.index(next(line for line in block if "uses: actions/checkout@" in line))
    assert block[checkout + 1 : checkout + 5] == [
        "        with:",
        "          persist-credentials: false",
        "          sparse-checkout: ci/requirements.txt",
        "          sparse-checkout-cone-mode: false",
    ]


def test_only_the_upload_jobs_can_get_the_trusted_publishing_token() -> None:
    assert [line.strip() for line in workflow_lines(PUBLISH) if "id-token" in line] == [
        "id-token: write # trusted publishing and attestation signing",
        "id-token: write # trusted publishing and attestation signing",
    ]
    for job in ("publish-pypi", "publish-testpypi"):
        assert job_permissions(job_block(PUBLISH, job))["id-token"] == "write"


@pytest.mark.parametrize(
    "forbidden",
    [
        "secrets.",
        "--index",
        "--username",
        "--password",
        "--token",
        "--no-attestations",
        "UV_PUBLISH_",
        "PRIVATE_PYPI",
        "zizmor: ignore",
        "contents: write",
        "gh release",
        "git tag",
        "git push",
    ],
)
def test_names_no_credential_private_index_suppression_or_release(forbidden: str) -> None:
    assert forbidden not in "\n".join(workflow_lines(PUBLISH))


def test_build_attests_nothing() -> None:
    assert ATTEST not in "\n".join(job_block(PUBLISH, "build"))


def in_job(job: str, change: Callable[[str], str]) -> Callable[[str], str]:
    """Return a change of the workflow's text that applies ``change`` to the job ``job`` only.

    The job's span runs as `workflow_text.job_block`'s does: from its ``  <job>:`` line
    under ``jobs:`` to the next non-blank line indented two spaces or less.

    Raises:
        MissingSectionError: The text has no ``jobs:`` line, or no ``  <job>:`` line after it.
    """

    def changed(text: str) -> str:
        lines = text.splitlines(keepends=True)
        bare = [line.removesuffix("\n") for line in lines]
        start = find_line(bare, f"  {job}:", PUBLISH, find_line(bare, "jobs:", PUBLISH))
        end = next(
            (
                i
                for i in range(start + 1, len(bare))
                if bare[i].strip() and len(bare[i]) - len(bare[i].lstrip(" ")) <= 2
            ),
            len(bare),
        )
        return "".join(lines[:start]) + change("".join(lines[start:end])) + "".join(lines[end:])

    return changed


def replaced(old: str, new: str) -> Callable[[str], str]:
    """Return a change that replaces the one ``old`` in a text with ``new``."""

    def change(text: str) -> str:
        assert text.count(old) == 1, old
        return text.replace(old, new)

    return change


def upload_line(text: str) -> str:
    """Return the one ``uv publish`` line of a job's text."""
    (line,) = re.findall(r"^        run: uv publish .*$", text, re.MULTILINE)
    return line


def attest_moved_after_upload(text: str) -> str:
    """Move a job's attest step from before its upload step to after it."""
    text = replaced(f"{ATTEST_LINE}\n\n", "")(text)
    line = upload_line(text)
    return replaced(line, f"{line}\n\n{ATTEST_LINE}")(text)


def no_attestations_flag(text: str) -> str:
    """Append ``--no-attestations`` to a job's ``uv publish`` line."""
    line = upload_line(text)
    return replaced(line, f"{line} --no-attestations")(text)


# Each planted change disables the attestations one way: given an upload job's name, the
# change to the workflow's text, and the one problem attestation_problems names for it.
DISABLED: list[tuple[str, Callable[[str], Callable[[str], str]], Callable[[str], str]]] = [
    (
        "attest step removed",
        lambda job: in_job(job, replaced(f"{ATTEST_LINE}\n\n", "")),
        lambda job: steps_problem(job, [head for head in attested_steps(job) if head != ATTEST]),
    ),
    (
        "attest step after the upload",
        lambda job: in_job(job, attest_moved_after_upload),
        lambda job: steps_problem(
            job, [*(head for head in attested_steps(job) if head != ATTEST), ATTEST]
        ),
    ),
    (
        "--no-attestations on the upload",
        lambda job: in_job(job, no_attestations_flag),
        lambda _: f"{PUBLISH}: turns the attestations' upload off",
    ),
    (
        "UV_PUBLISH_NO_ATTESTATIONS for the whole workflow",
        lambda _: replaced(
            "\npermissions: {}\n", '\nenv:\n  UV_PUBLISH_NO_ATTESTATIONS: "1"\n\npermissions: {}\n'
        ),
        lambda _: f"{PUBLISH}: turns the attestations' upload off",
    ),
    (
        "uv settings from the job's environment",
        lambda job: in_job(
            job,
            replaced(
                "    timeout-minutes: 10\n",
                "    timeout-minutes: 10\n    env:\n      UV_CONFIG_FILE: ci/uv.toml\n",
            ),
        ),
        lambda job: f"{job}: has an env: block",
    ),
    (
        "attest step given its own paths",
        lambda job: in_job(
            job,
            replaced(ATTEST_LINE, f"{ATTEST_LINE}\n        with:\n          paths: nothing/*"),
        ),
        lambda job: f"{job}: the attest step has keys of its own: ['with:', 'paths: nothing/*']",
    ),
    (
        "attest action unpinned",
        lambda job: in_job(job, replaced(ATTEST_LINE.split("@")[1], "v0.0.7")),
        lambda job: f"{job}: the attest step isn't pinned to a commit: - uses: {ATTEST}@v0.0.7",
    ),
]


@pytest.mark.parametrize("job", list(UPLOAD_JOBS))
@pytest.mark.parametrize(
    ("change", "problem"),
    [pytest.param(change, problem, id=name) for name, change, problem in DISABLED],
)
def test_each_way_of_disabling_the_attestations_is_found(
    job: str,
    change: Callable[[str], Callable[[str], str]],
    problem: Callable[[str], str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text = (workflow_text.WORKFLOWS / PUBLISH).read_text(encoding="utf-8")
    (tmp_path / PUBLISH).write_text(change(job)(text), encoding="utf-8")
    monkeypatch.setattr(workflow_text, "WORKFLOWS", tmp_path)
    assert attestation_problems(job) == [problem(job)]


def test_a_planted_change_to_a_job_the_workflow_lacks_names_the_missing_job() -> None:
    text = (workflow_text.WORKFLOWS / PUBLISH).read_text(encoding="utf-8")
    message = f"{PUBLISH}: no '  publish-nowhere:' line"
    with pytest.raises(MissingSectionError, match=f"^{re.escape(message)}$"):
        in_job("publish-nowhere", lambda job_text: job_text)(text)


@pytest.mark.parametrize("name", [PUBLISH, "release.yml"])
def test_never_names_greenseed(name: str) -> None:
    assert "greenseed" not in "\n".join(workflow_lines(name)).lower()


def test_every_action_is_pinned_to_a_commit() -> None:
    uses, unpinned = uses_lines(PUBLISH)
    assert uses
    assert unpinned == []


def test_a_manual_run_starts_no_release_run() -> None:
    assert top_block("release.yml", "on") == ["on:", "  push:", "    tags:", '      - "v*"']
