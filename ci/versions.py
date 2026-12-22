"""Tell a release from a pre-release, for the release workflows.

A tag's version may be written under PEP 440 or SemVer. A version both schemes
accept is read as PEP 440, as PyPI reads it.

`release_notes.py --prerelease` imports `is_prerelease` for `release.yml`, and
`release_notes.py --full-release` imports `is_full_release` for `pages.yml`.
`tests/ci/test_signature_versions.py` compares `_read`, its key included, with the
signature check's copy, which orders releases by that key. Standard library only, so the
workflows need nothing but the runner's ``python3``.
"""

import re
import sys
from typing import NamedTuple, TypeAlias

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

ReleaseKey: TypeAlias = tuple[int, tuple[int, ...], int]


class _Version(NamedTuple):
    prerelease: bool
    # Leaves out the pre-release and development parts, so it orders releases only.
    key: ReleaseKey


def _read(version: str) -> _Version | None:
    """Read ``version`` as PEP 440, else as SemVer, as PyPI reads a version both accept.

    Args:
        version: The version without the tag's leading ``v``.

    Returns:
        Whether it is a pre-release, and its key; None for a string that is no
        version.
    """
    if pep_440 := _PEP_440.fullmatch(version):
        prerelease = bool(pep_440["pre"] or pep_440["dev"])
        epoch = int(pep_440["epoch"] or 0)
        numbers = [int(n) for n in pep_440["release"].split(".")]
        post = -1 if pep_440["post"] is None else int(pep_440["post_n1"] or pep_440["post_n2"] or 0)
    elif semver := _SEMVER.fullmatch(version):
        prerelease = bool(semver["prerelease"])
        epoch, numbers, post = 0, [int(n) for n in semver.groups()[:3]], -1
    else:
        return None
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()
    return _Version(prerelease, (epoch, tuple(numbers), post))


def is_prerelease(version: str) -> bool:
    """Return whether ``version`` is a pre-release under PEP 440 or SemVer.

    A version both schemes accept is read as PEP 440, as PyPI reads it, so
    ``1.2.0-1`` is a post-release there and not a pre-release.

    Args:
        version: The version without the tag's leading ``v``.

    Returns:
        True for a PEP 440 pre-release or development release (``1.2.0rc1``,
        ``1.2.0.dev3``) or a SemVer pre-release (``1.2.0-alpha.1``).
    """
    read = _read(version)
    return read is not None and read.prerelease


def is_full_release(version: str) -> bool:
    """Return whether ``version`` is a version under PEP 440 or SemVer and no pre-release.

    Args:
        version: The version without the tag's leading ``v``.

    Returns:
        True for a release or post-release (``1.2.0``, ``1.2.0.post1``); False for a
        pre-release and for a string that is no version (``5-wip``).
    """
    read = _read(version)
    return read is not None and not read.prerelease


def main(argv: list[str]) -> int:
    """Refuse every argument: the script has no mode of its own.

    A caller of a removed mode then fails instead of exiting 0 with nothing printed.

    Args:
        argv: The arguments after the script's name.

    Returns:
        The exit status: 0 for no argument, with nothing printed; 2 for any
        argument, with a usage line on stderr.
    """
    if argv:
        sys.stderr.write(f"usage: versions.py takes no arguments, got: {' '.join(argv)}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
