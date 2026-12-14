"""Check that a directory holds exactly one py3-none-any wheel and one sdist, for both release workflows.

``dist_shape.py DIRECTORY`` is the one definition of the check:
`publish-pypi.yml`'s build job runs it on ``dist``, and `release.yml`'s
read-only assets job on the tag's publish run's downloaded ``dist`` artifact.

When the directory's entries are exactly one ``*-py3-none-any.whl`` and one
``*.tar.gz``, it prints ``wheel=<name>`` and ``sdist=<name>`` (file names, for
``$GITHUB_OUTPUT``) and exits 0. Otherwise it prints nothing there and one
``::error::`` on stderr naming every entry, dot-files and directories included,
and exits 1. Standard library only, importing no other ``ci/`` module, so a job
can run it from a sparse checkout of this file.
"""

import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    """Print the wheel's and the sdist's names, once the directory holds only those two.

    Args:
        argv: The directory to check.

    Returns:
        The exit status: 0; 1 when the directory holds anything but one
        py3-none-any wheel and one sdist; 2 for bad arguments.
    """
    if len(argv) != 1:
        sys.stderr.write("usage: dist_shape.py DIRECTORY\n")
        return 2
    directory = Path(argv[0])
    names = sorted(entry.name for entry in directory.iterdir())
    wheels = [name for name in names if name.endswith("-py3-none-any.whl")]
    sdists = [name for name in names if name.endswith(".tar.gz")]
    if len(wheels) == 1 and len(sdists) == 1 and names == sorted(wheels + sdists):
        sys.stdout.write(f"wheel={wheels[0]}\nsdist={sdists[0]}\n")
        return 0
    where = directory.as_posix()
    found = " ".join(f"{where}/{name}" for name in names) or "nothing"
    sys.stderr.write(
        f"::error::Expected one py3-none-any wheel and one sdist in {where}/, found: {found}\n"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
