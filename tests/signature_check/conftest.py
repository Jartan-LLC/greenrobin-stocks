"""Builders for the made-up surfaces and package sources the signature check's tests use."""

import io
import tarfile
from collections.abc import Mapping, Sequence
from pathlib import Path

from tests.signature_check.baseline import GitResult
from tests.signature_check.records import (
    ClientMethod,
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

# The git commands the baseline runs, in order, and the archive of the release v4.0.0.
INSIDE = ("rev-parse", "--is-inside-work-tree")
SHALLOW = ("rev-parse", "--is-shallow-repository")
TAGS = ("tag", "--merged", "HEAD", "--list", "v*")
ARCHIVE = ("archive", "--format=tar", "refs/tags/v4.0.0", "--", "src")
TRUE = GitResult(0, b"true\n", "")
FALSE = GitResult(0, b"false\n", "")

# A made-up package the reader can import: both clients, a model, an exception with its own
# constructor, a caller-built type with one and a type without.
SOURCE_BODY = """\
from greenrobin_stocks._models.model import Model

__version__ = "4.0.0"


class Thing(Model):
    pass


class Oops(Exception):
    def __init__(self, message: str, *, code: int = 0) -> None:
        super().__init__(message)


class NoPrice:
    def __init__(self, size: int = 3) -> None:
        self.size = size


class Plain:
    pass


class Client:
    def __init__(self, *, timeout: float = 10.0) -> None:
        self.timeout = timeout

    def get_thing(self, symbol: str, /, *, raw: bool = False) -> Thing:
        return Thing()


class AsyncClient:
    def __init__(self, *, timeout: float = 10.0) -> None:
        self.timeout = timeout

    async def get_thing(self, symbol: str, /, *, raw: bool = False) -> Thing:
        return Thing()


__all__ = ["Client", "AsyncClient", "Thing", "Oops", "NoPrice", "Plain"]
"""


def param(
    name: str,
    kind: ParameterKind = "positional-or-keyword",
    default: str | None = None,
    annotation: str | None = None,
) -> Param:
    """One parameter record."""
    return Param(name, kind, default, annotation)


def sig(owner: str, name: str, *parameters: Param, returns: str | None = None) -> Signature:
    """One constructor record."""
    return Signature(owner, name, parameters, returns)


def method(
    owner: str,
    name: str,
    *parameters: Param,
    returns: str | None = None,
    coroutine: bool = False,
) -> ClientMethod:
    """One client method record, a plain function unless ``coroutine``."""
    return ClientMethod(owner, name, parameters, returns, coroutine)


def surface(
    *,
    version: str = "4.0.0",
    exports: Mapping[str, ExportKind] | None = None,
    methods: tuple[ClientMethod, ...] = (),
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


def write_source(directory: Path, body: str = SOURCE_BODY) -> Path:
    """Write a made-up ``greenrobin_stocks`` package under ``directory``, and return it."""
    package = directory / "greenrobin_stocks"
    (package / "_models").mkdir(parents=True)
    (package / "__init__.py").write_text(body, encoding="utf-8")
    (package / "_models" / "__init__.py").write_text("", encoding="utf-8")
    (package / "_models" / "model.py").write_text("class Model:\n    pass\n", encoding="utf-8")
    return directory


def tar_of(directory: Path, prefix: str = "src") -> bytes:
    """A tar of every file under ``directory``, each member under ``prefix/``."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                archive.add(path, f"{prefix}/{path.relative_to(directory).as_posix()}")
    return buffer.getvalue()


class FakeGit:
    """A git runner answering each command with a recorded result, or raising it."""

    def __init__(self, answers: Mapping[tuple[str, ...], GitResult | Exception]) -> None:
        self.answers = dict(answers)
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, args: Sequence[str]) -> GitResult:
        self.calls.append(tuple(args))
        answer = self.answers[tuple(args)]
        if isinstance(answer, Exception):
            raise answer
        return answer
