"""Read a version as the release scripts do, and pick the last release among the tags.

A version is read as PEP 440, else as SemVer. A release is final when it has no pre-release
and no development part; a post-release is final. Releases order by epoch, release numbers
without trailing zeros, then post number, so ``v4.0`` and ``v4.0.0`` are the same release.
"""

import re
from collections.abc import Iterable
from typing import NamedTuple

# Copied from ci/versions.py, which decides "Latest" for release.yml: the check must agree
# with it on what a release is, and tests/ can't import ci/ (the sdist leaves ci/ out).
# PEP 440's own pattern (its Appendix B), without the leading `v` the tag loses.
_PEP_440 = re.compile(
    r"""
    (?:(?P<epoch>[0-9]+)!)?
    (?P<release>[0-9]+(?:\.[0-9]+)*)
    (?P<pre>[-_.]?(?P<pre_l>a|b|c|rc|alpha|beta|pre|preview)[-_.]?(?P<pre_n>[0-9]+)?)?
    (?P<post>(?:-(?P<post_n1>[0-9]+))|(?:[-_.]?(?P<post_l>post|rev|r)[-_.]?(?P<post_n2>[0-9]+)?))?
    (?P<dev>[-_.]?(?P<dev_l>dev)[-_.]?(?P<dev_n>[0-9]+)?)?
    (?:\+(?P<local>[a-z0-9]+(?:[-_.][a-z0-9]+)*))?
    """,
    re.VERBOSE | re.IGNORECASE,
)
# The pattern semver.org gives for SemVer 2.0.0.
_SEMVER = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-(?P<prerelease>(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*)?"
)


class Version(NamedTuple):
    """A version as read: whether it is final, its major and its release order key."""

    final: bool
    # (epoch, first release number): a higher one is a new major.
    major: tuple[int, int]
    # Leaves out the pre-release and development parts, so it orders final releases only.
    key: tuple[int, tuple[int, ...], int]

    def next_major(self) -> str:
        """The first release of the next major, such as ``5.0.0`` after ``4.0.0``."""
        epoch, major = self.major
        return f"{epoch}!{major + 1}.0.0" if epoch else f"{major + 1}.0.0"


def read_version(text: str) -> Version | None:
    """Read ``text`` as PEP 440, else as SemVer.

    Args:
        text: A version, without a tag's leading ``v``.

    Returns:
        The version; None for a string that is no version.
    """
    if pep_440 := _PEP_440.fullmatch(text):
        final = not (pep_440["pre"] or pep_440["dev"])
        epoch = int(pep_440["epoch"] or 0)
        numbers = [int(n) for n in pep_440["release"].split(".")]
        post = -1 if pep_440["post"] is None else int(pep_440["post_n1"] or pep_440["post_n2"] or 0)
    elif semver := _SEMVER.fullmatch(text):
        final = not semver["prerelease"]
        epoch, numbers, post = 0, [int(n) for n in semver.groups()[:3]], -1
    else:
        return None
    major = numbers[0]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    return Version(final, (epoch, major), (epoch, tuple(numbers), post))


def last_release(tags: Iterable[str]) -> tuple[str, Version] | None:
    """The highest final release among tags named ``v`` and a version.

    Args:
        tags: Tag names; names that aren't ``v`` and a final version are ignored.

    Returns:
        The tag and its version; of tags naming the same release, the first by name.
        None when no tag names a final release.
    """
    releases: list[tuple[str, Version]] = []
    for tag in tags:
        if not tag.startswith("v"):
            continue
        version = read_version(tag.removeprefix("v"))
        if version is not None and version.final:
            releases.append((tag, version))
    if not releases:
        return None
    highest = max(version.key for _, version in releases)
    return min(release for release in releases if release[1].key == highest)
