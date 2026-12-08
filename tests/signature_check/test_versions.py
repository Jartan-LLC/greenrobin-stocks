"""Versions read as the release scripts read them, and the last release among recorded tags."""

import pytest

from tests.signature_check.versions import Version, last_release, read_version

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("text", "final", "major"),
    [
        ("4.0.0", True, (0, 4)),
        ("4.1", True, (0, 4)),
        ("4.0.0.post1", True, (0, 4)),
        ("4.0.0-1", True, (0, 4)),
        ("1!2.0.0", True, (1, 2)),
        ("4.0.0+local.5", True, (0, 4)),
        ("5.0.0rc1", False, (0, 5)),
        ("4.0.0a2", False, (0, 4)),
        ("4.0.0.dev1", False, (0, 4)),
        ("4.0.0-rc.1", False, (0, 4)),
        ("4.0.0-alpha", False, (0, 4)),
    ],
)
def test_a_version_is_read_as_pep_440_else_semver(
    text: str, final: bool, major: tuple[int, int]
) -> None:
    version = read_version(text)

    assert version is not None
    assert (version.final, version.major) == (final, major)


@pytest.mark.parametrize("text", ["", "next", "4.0.0.x", "v4.0.0", "4..0", "four"])
def test_a_string_that_is_no_version_reads_as_none(text: str) -> None:
    assert read_version(text) is None


def test_trailing_zeros_and_a_post_release_order_as_pep_440_does() -> None:
    versions = [read_version(text) for text in ("4.0", "4.0.0", "4.0.0.post1", "4.0.1")]

    keys = [version.key for version in versions if version is not None]

    assert keys[0] == keys[1]
    assert keys[1] < keys[2] < keys[3]


@pytest.mark.parametrize(("text", "expected"), [("4.2.1", "5.0.0"), ("1!3.0", "1!4.0.0")])
def test_the_next_major_is_the_major_plus_one(text: str, expected: str) -> None:
    version = read_version(text)

    assert version is not None
    assert version.next_major() == expected


def test_the_highest_final_v_tag_is_the_last_release() -> None:
    tags = ["v3.9.0", "v4.0.0", "v4.0.1", "v4.0.2-rc.1", "v4.1.0rc1", "v4.1.0.dev1"]

    found = last_release(tags)

    assert found is not None
    assert found[0] == "v4.0.1"


@pytest.mark.parametrize(
    "tags",
    [
        [],
        ["v4.0.0-rc.1", "v4.0.0rc1", "v4.0.0.dev1", "vnext", "4.0.0", "release-4.0.0", "V4.0.0"],
    ],
)
def test_pre_releases_non_versions_and_unprefixed_tags_are_never_the_last_release(
    tags: list[str],
) -> None:
    assert last_release(tags) is None


def test_a_3_x_tag_is_never_the_last_release() -> None:
    assert last_release(["v3.4.0", "v3.4.16"]) is None


def test_a_3_x_tag_after_4_0_0_does_not_hide_it() -> None:
    found = last_release(["v3.4.17", "v4.0.0"])

    assert found is not None
    assert found[0] == "v4.0.0"


def test_a_post_release_is_final_and_higher_than_its_release() -> None:
    found = last_release(["v4.0.0", "v4.0.0.post1"])

    assert found is not None
    assert found[0] == "v4.0.0.post1"


def test_tags_naming_the_same_release_pick_one_name_whatever_their_order() -> None:
    tags = ["v4.0.0", "v4.0", "v3.0.0"]

    found = [last_release(order) for order in (tags, list(reversed(tags)))]

    assert [release[0] for release in found if release] == ["v4.0", "v4.0"]
    assert all(isinstance(release[1], Version) for release in found if release)
