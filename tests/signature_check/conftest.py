"""Builders for the made-up surfaces the signature check's tests use."""

from collections.abc import Mapping

from tests.signature_check.records import (
    Export,
    ExportKind,
    Param,
    ParameterKind,
    Signature,
    Surface,
)
from tests.signature_check.rule import Release
from tests.signature_check.versions import read_version

TAG = "v4.0.0"


def param(
    name: str,
    kind: ParameterKind = "positional-or-keyword",
    default: str | None = None,
    annotation: str | None = None,
) -> Param:
    """One parameter record."""
    return Param(name, kind, default, annotation)


def sig(owner: str, name: str, *parameters: Param, returns: str | None = None) -> Signature:
    """One signature record."""
    return Signature(owner, name, parameters, returns)


def surface(
    *,
    version: str = "4.0.0",
    exports: Mapping[str, ExportKind] | None = None,
    methods: tuple[Signature, ...] = (),
    constructors: tuple[Signature, ...] = (),
    problems: tuple[str, ...] = (),
) -> Surface:
    """A surface; the two clients are exported when ``exports`` is None."""
    clients: dict[str, ExportKind] = {"Client": "client", "AsyncClient": "client"}
    listed = clients if exports is None else exports
    return Surface(
        version,
        tuple(Export(name, kind) for name, kind in listed.items()),
        methods,
        constructors,
        problems,
    )


def release(released: Surface, tag: str = TAG) -> Release:
    """The release ``tag`` with the given surface."""
    version = read_version(tag.removeprefix("v"))
    assert version is not None
    return Release(tag, version, released)
