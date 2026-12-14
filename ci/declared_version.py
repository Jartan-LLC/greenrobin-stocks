"""Read the declared version for `publish-pypi.yml`'s build, and check a tag against it.

The build job runs ``declared_version.py REF_TYPE REF_NAME`` from the
repository root, given the runner's ``GITHUB_REF_TYPE`` and
``GITHUB_REF_NAME``. It reads ``__version__`` from
``src/greenrobin_stocks/__init__.py`` without importing the package, so it needs
none of the package's dependencies. On a tag, the tag must be ``v`` followed by
that version as written: ``v4.0.0-rc.1`` doesn't match ``4.0.0rc1``. On a
branch (a manual run) there is no tag to check.

It prints ``version=<declared version>`` for ``$GITHUB_OUTPUT``. On a failure it
prints nothing there and one ``::error::`` on stderr. Standard library only, so
the workflow needs nothing but the runner's Python.
"""

import ast
import sys
from pathlib import Path

INIT = Path("src/greenrobin_stocks/__init__.py")


def declared_version(source: str) -> str | None:
    """Return the first module-level ``__version__ = "<string>"`` in ``source``.

    Args:
        source: The text of a Python module.

    Returns:
        The assigned string, or ``None`` when no module-level assignment of a
        string literal to ``__version__`` exists.
    """
    for node in ast.parse(source).body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            return node.value.value
    return None


def main(argv: list[str]) -> int:
    """Print the declared version, once the ref passes the tag check.

    Args:
        argv: The ref type (``tag`` or ``branch``) and the ref name.

    Returns:
        The exit status: 0; 1 when there is no string-literal ``__version__``
        or a tag isn't ``v`` and that version; 2 for bad arguments, a ref type
        other than ``tag`` or ``branch`` included, so an unknown one never skips
        the tag check.
    """
    match argv:
        case ["tag" | "branch" as ref_type, ref_name]:
            init = INIT.as_posix()
            version = declared_version(INIT.read_text(encoding="utf-8"))
            if version is None:
                sys.stderr.write(f"::error::{init} has no string-literal __version__\n")
                return 1
            if ref_type == "tag" and ref_name != f"v{version}":
                sys.stderr.write(
                    f"::error::Tag {ref_name} doesn't match __version__ '{version}' in {init}\n"
                )
                return 1
            sys.stdout.write(f"version={version}\n")
            return 0
        case _:
            sys.stderr.write("usage: declared_version.py tag|branch REF_NAME\n")
            return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
