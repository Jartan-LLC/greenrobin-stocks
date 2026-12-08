"""Tests for what `publish-pypi.yml` uploads, where to, and with which permissions.

No workflow runs here: each test reads the workflow as text. A tag push uploads
to PyPI from the ``pypi`` environment, a manual run to TestPyPI from
``testpypi``, both by trusted publishing, and only after the ``build`` job's
checks pass.
"""

import re
from dataclasses import dataclass

import pytest
from workflow_text import (
    job_block,
    job_permissions,
    step_script,
    top_block,
    uses_lines,
    workflow_lines,
)

pytestmark = pytest.mark.unit

PUBLISH = "publish-pypi.yml"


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


UPLOADS = [
    pytest.param(
        Upload(
            job="publish-pypi",
            condition="github.event_name == 'push'",
            environment="pypi",
            step="Upload to PyPI",
            publish_url="https://upload.pypi.org/legacy/",
            check_url="https://pypi.org/simple/",
            other_index="test.pypi.org",
        ),
        id="pypi",
    ),
    pytest.param(
        Upload(
            job="publish-testpypi",
            condition="github.event_name == 'workflow_dispatch'",
            environment="testpypi",
            step="Upload to TestPyPI",
            publish_url="https://test.pypi.org/legacy/",
            check_url="https://test.pypi.org/simple/",
            other_index="//upload.pypi.org",
        ),
        id="testpypi",
    ),
]


@pytest.mark.parametrize("upload", UPLOADS)
def test_each_upload_job_uploads_the_build_to_its_own_index_only(upload: Upload) -> None:
    block = job_block(PUBLISH, upload.job)
    assert "    needs: build" in block
    assert [line for line in block if line.startswith("    if:")] == [f"    if: {upload.condition}"]
    assert [line for line in block if line.startswith("    environment:")] == [
        f"    environment: {upload.environment}"
    ]
    assert job_permissions(block) == {"contents": "read", "id-token": "write"}
    assert step_heads(block) == [
        "actions/checkout",
        "astral-sh/setup-uv",
        "actions/download-artifact",
        upload.step,
    ]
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
        "id-token: write # trusted publishing",
        "id-token: write # trusted publishing",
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


@pytest.mark.parametrize("name", [PUBLISH, "release.yml"])
def test_never_names_greenseed(name: str) -> None:
    assert "greenseed" not in "\n".join(workflow_lines(name)).lower()


def test_every_action_is_pinned_to_a_commit() -> None:
    uses, unpinned = uses_lines(PUBLISH)
    assert uses
    assert unpinned == []


def test_a_manual_run_starts_no_release_run() -> None:
    assert top_block("release.yml", "on") == ["on:", "  push:", "    tags:", '      - "v*"']
