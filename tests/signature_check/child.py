"""The surface child: read one ``greenrobin_stocks`` surface and write it as JSON.

Run from the directory holding the ``tests`` package::

    python -m tests.signature_check.child [SOURCE]

With ``SOURCE``, a directory holding a ``greenrobin_stocks`` package, that directory goes
ahead of every other import path entry and the package read must come from it; without it,
the installed package is read. The surface is read with the API diff report's reader, each
client method with its coroutine flag, plus the constructors of the exported exceptions and
other non-model classes, read by the same reader's per-class function. It writes the JSON on
stdout and exits 0, or writes the error on stderr and exits 1. Importing this module only
defines names: the package and the reader are imported when it runs.
"""

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from tests.signature_check.records import (
    CONSTRUCTED_KINDS,
    ClientMethod,
    Export,
    Param,
    Signature,
    Surface,
    surface_to_json,
)

if TYPE_CHECKING:
    # For the annotation only: importing the reader imports the package.
    from tests.api_diff.surface import Method


class SourceMismatchError(Exception):
    """The package imported isn't the one under the source directory."""


def main(argv: Sequence[str] | None = None) -> int:
    """Read the surface named by ``argv`` and write it on stdout.

    Args:
        argv: Nothing for the installed package, or one source directory; the command line
            when None.

    Returns:
        0 when the surface was written; 1 when it couldn't be read; 2 for bad arguments.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) > 1:
        sys.stderr.write("usage: python -m tests.signature_check.child [SOURCE]\n")
        return 2
    try:
        surface = read(Path(args[0]) if args else None)
    except Exception as error:
        sys.stderr.write(f"{type(error).__name__}: {error}\n")
        return 1
    sys.stdout.write(surface_to_json(surface))
    return 0


def read(source: Path | None) -> Surface:
    """Import the package, from ``source`` when given, and read its surface.

    Raises:
        SourceMismatchError: The package imported doesn't lie under ``source``.
    """
    if source is not None:
        sys.path.insert(0, str(source))
    # Imported here, after the path is set: whichever greenrobin_stocks comes first is read.
    import greenrobin_stocks  # noqa: PLC0415

    if source is not None:
        loaded = Path(greenrobin_stocks.__file__ or "").resolve()
        if not loaded.is_relative_to(source.resolve()):
            raise SourceMismatchError(
                f"greenrobin_stocks was imported from {loaded}, not from under {source}"
            )
    from tests.api_diff.surface import read_methods, read_surface  # noqa: PLC0415
    from tests.client.surface import package_owned  # noqa: PLC0415

    surface = read_surface()
    exported: dict[type, str] = {}
    for name in greenrobin_stocks.__all__:
        obj: object = getattr(greenrobin_stocks, name)
        if isinstance(obj, type):
            exported.setdefault(obj, name)
    constructors: list[Signature] = []
    problems = list(surface.problems)
    for export in surface.exports:
        cls: object = getattr(greenrobin_stocks, export.name)
        if export.kind not in CONSTRUCTED_KINDS or not isinstance(cls, type):
            continue
        methods, found = read_methods(
            cls, client=export.name, owned=package_owned, exported=exported
        )
        constructors += [_signature(m) for m in methods if m.name == "__init__"]
        # Other methods of exported classes are never compared, so only the constructor's
        # problems count.
        problems += [p for p in found if p.startswith(f"{export.name}.__init__: ")]
    version: object = greenrobin_stocks.__version__
    if not isinstance(version, str):
        raise TypeError(f"__version__ is a {type(version).__name__}, not a string")
    return Surface(
        version=version,
        exports=tuple(Export(e.name, e.kind) for e in surface.exports),
        methods=tuple(_client_method(m) for m in surface.methods),
        constructors=tuple(constructors),
        problems=tuple(problems),
    )


def _signature(method: "Method") -> Signature:
    return Signature(method.client, method.name, _parameters(method), method.returns)


def _client_method(method: "Method") -> ClientMethod:
    return ClientMethod(
        method.client, method.name, _parameters(method), method.returns, method.coroutine
    )


def _parameters(method: "Method") -> tuple[Param, ...]:
    return tuple(Param(p.name, p.kind, p.default, p.annotation) for p in method.parameters)


if __name__ == "__main__":
    sys.exit(main())
