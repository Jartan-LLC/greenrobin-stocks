"""The signature check's copy of the version reader reads every version as `ci/versions.py` does.

`release.yml` publishes a tag as a pre-release or a release as `ci/versions.py` reads it
(through `release_notes.py --prerelease`), and the signature check takes the highest final
release as its baseline through its own copy, which lives under `tests/` because the sdist
leaves `ci/` out. This file is left out of the sdist too, so it can import both.
"""

import pytest

from ci.versions import _read
from tests.signature_check.versions import read_version

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "text",
    [
        "4.0.0",
        "4.0",
        "4.1.2",
        "4.0.0.post1",
        "4.0.0-1",
        "4.0.0.post",
        "4.0.0rev2",
        "1!2.0.0",
        "4.0.0+local.5",
        "5.0.0rc1",
        "4.0.0a2",
        "4.0.0.dev1",
        "4.0.0.post1.dev2",
        "4.0.0-rc.1",
        "4.0.0-alpha",
        "4.0.0-alpha.1+build.5",
        "4.0.0+build-7",
        "4.0.0-0",
        "4.0.0-",
        "4",
        "release",
        "",
    ],
)
def test_both_readers_agree_on_finality_and_order(text: str) -> None:
    ci = _read(text)
    copy = read_version(text)
    if ci is None or copy is None:
        assert ci is copy is None
        return
    assert (not copy.final, copy.key) == (ci.prerelease, ci.key)
