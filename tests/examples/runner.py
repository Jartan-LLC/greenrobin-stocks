"""The example runner: find the published Python blocks, then run each against its replies.

A runnable block is a fenced block whose info string's first word is ``python``, in
``README.md`` or in a page under ``tests/examples/pages/``. Its name is the info string's
second word (```` ```python quotes-client ````), and its replies come from
``tests.examples.replies.<module>``'s ``REPLIES[<name>]``, so a block keeps its replies
when others are added, removed or moved. A block with no name gets none.

Each file is walked once: ``walk`` gives everything the checks read from one pass over its
lines, and ``project_walks`` holds the project's walks for the whole run. The files are found
from this file's location, so the same tests run in the checkout and in the unpacked sdist.
"""

import asyncio
import functools
import getpass
import importlib
import logging
import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, TextIO, cast

import httpx2
import pytest

from tests.conftest import HttpMock
from tests.harness import ScriptedStream

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PAGES = "tests/examples/pages"
REPLIES_PACKAGE = "tests.examples.replies"
LIBRARY_LOGGER = "greenrobin_stocks"
PROMPTED_PASSWORD = "made-up-password"  # noqa: S105 -- made up, answers the runner's prompt

Registration = Callable[[HttpMock, ScriptedStream], None]
"""Registers a block's replies: HTTP answers on the suite mock, and the quote stream's script."""

_OPENING_FENCE = re.compile(r"^( *)(`{3,}|~{3,})(.*)$")
_COLON_FENCE = re.compile(r"^ *:{3,}(\{.*)$")
# Sphinx highlights a block in any of these as Python.
_PYTHON_LEXERS = frozenset({"python", "py", "py3", "python3", "pycon", "python-console"})
# MyST directives whose body is shown as written; every other directive's body is parsed as
# Markdown, so a fence inside it renders.
_LITERAL_DIRECTIVES = frozenset({"{code-block}", "{sourcecode}", "{code}", "{code-cell}"})


@dataclass(frozen=True)
class Runnable:
    """One runnable block of a walked file: its ordinal, its name (None if unnamed) and its body."""

    number: int
    name: str | None
    text: str


@dataclass(frozen=True)
class Walk:
    """What one pass over a Markdown file gives the checks.

    Attributes:
        blocks: Each runnable block, in file order.
        unrun: The info string of each fence that renders as Python but doesn't run.
        outside: Each line outside the backtick and tilde fences, in order.
    """

    blocks: tuple[Runnable, ...]
    unrun: tuple[str, ...]
    outside: tuple[str, ...]


@dataclass(frozen=True)
class Block:
    """One runnable block: its file's path from the project root, ordinal, name and body."""

    path: str
    number: int
    name: str | None
    text: str

    @property
    def label(self) -> str:
        """The block's name, or ``block-<N>`` when it has none."""
        return self.name or f"block-{self.number}"

    @property
    def test_id(self) -> str:
        """The block's test id, ``<path>-<name>``."""
        return f"{self.path}-{self.label}"

    @property
    def filename(self) -> str:
        """The file name the block is compiled under, so a traceback names file and block."""
        return f"<{self.path} {self.name or f'block {self.number}'}>"


def opening_fence(line: str) -> re.Match[str] | None:
    """The line's opening fence, or None: a backtick fence's info string holds no backtick."""
    opening = _OPENING_FENCE.match(line)
    if opening is None or (opening[2][0] == "`" and "`" in opening[3]):
        return None
    return opening


def closes(line: str, run: str) -> bool:
    """Whether ``line`` closes the fence opened by ``run``: the same character, at least as many."""
    stripped = line.strip()
    return len(stripped) >= len(run) and stripped == run[0] * len(stripped)


def _dedent(line: str, indent: int) -> str:
    leading = len(line) - len(line.lstrip(" "))
    return line[min(indent, leading) :]


def _is_unrun_python(info: str) -> bool:
    words = info.split()
    if not words or words[0] == "python":
        return False
    lexer = words[1] if words[0].startswith("{") and len(words) > 1 else words[0]
    return lexer.lower() in _PYTHON_LEXERS


def walk(markdown: str) -> Walk:
    """Walk ``markdown``'s lines once, giving its runnable blocks, unrun Python and outside lines.

    An unrun Python fence is one named for a Python lexer other than ``python``, or a MyST
    directive fence whose argument is one: ```` ```{code-block} python ```` or
    ``:::{code-block} python``. The body of a backtick or tilde directive fence other than a
    code directive is walked too, as MyST renders it; its lines don't count as outside.
    """
    lines = markdown.splitlines()
    blocks: list[Runnable] = []
    infos: list[str] = []
    outside: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if colon := _COLON_FENCE.match(line):
            infos.append(colon[1].strip())
        opening = opening_fence(line)
        if opening is None:
            outside.append(line)
            continue
        indent, run, info = len(opening[1]), opening[2], opening[3].strip()
        body: list[str] = []
        while index < len(lines) and not closes(lines[index], run):
            body.append(_dedent(lines[index], indent) + "\n")
            index += 1
        index += 1
        words = info.split()
        if words[:1] == ["python"]:
            name = words[1] if len(words) > 1 else None
            blocks.append(Runnable(len(blocks) + 1, name, "".join(body)))
            continue
        infos.append(info)
        if info.startswith("{") and words[0] not in _LITERAL_DIRECTIVES:
            inner = walk("".join(body))
            start = len(blocks)
            blocks += [Runnable(start + b.number, b.name, b.text) for b in inner.blocks]
            infos += inner.unrun
    return Walk(tuple(blocks), tuple(i for i in infos if _is_unrun_python(i)), tuple(outside))


def example_files(root: Path) -> list[Path]:
    """``README.md``, then each page under ``root``, in sorted order; only those that exist."""
    files = [root / "README.md", *sorted((root / PAGES).glob("*.md"))]
    return [file for file in files if file.is_file()]


def walk_files(root: Path) -> dict[str, Walk]:
    """Walk each of ``example_files(root)`` once, keyed by its path from ``root``."""
    return {
        file.relative_to(root).as_posix(): walk(file.read_text(encoding="utf-8"))
        for file in example_files(root)
    }


@functools.cache
def project_walks() -> Mapping[str, Walk]:
    """The project's walks, ``walk_files(PROJECT_ROOT)``, made once for the whole run."""
    return walk_files(PROJECT_ROOT)


def collect(walks: Mapping[str, Walk]) -> list[Block]:
    """Every runnable block of ``walks``, file by file in their order."""
    return [
        Block(path, block.number, block.name, block.text)
        for path, walked in walks.items()
        for block in walked.blocks
    ]


def unrun_python_fences(walks: Mapping[str, Walk]) -> list[str]:
    """Each fence of ``walks`` that renders as Python but doesn't run, as ``<path> (<info>)``."""
    return [f"{path} ({info})" for path, walked in walks.items() for info in walked.unrun]


def duplicate_names(walks: Mapping[str, Walk]) -> dict[str, list[str]]:
    """The block names that a file of ``walks`` uses more than once, by path."""
    duplicates: dict[str, list[str]] = {}
    for path, walked in walks.items():
        counts = Counter(block.name for block in walked.blocks if block.name is not None)
        if twice := sorted(name for name, count in counts.items() if count > 1):
            duplicates[path] = twice
    return duplicates


def replies_module(path: str) -> str:
    """The dotted name of the module holding the replies for the file at ``path``."""
    stem = "readme" if path == "README.md" else PurePosixPath(path).stem.replace("-", "_")
    return f"{REPLIES_PACKAGE}.{stem}"


def unmatched_replies(root: Path) -> list[str]:
    """The path of each replies module under ``root`` that no file of ``example_files`` maps to."""
    used = {replies_module(file.relative_to(root).as_posix()) for file in example_files(root)}
    folder = root.joinpath(*REPLIES_PACKAGE.split("."))
    return [
        module.relative_to(root).as_posix()
        for module in sorted(folder.glob("*.py"))
        if module.stem != "__init__" and f"{REPLIES_PACKAGE}.{module.stem}" not in used
    ]


def replies_in(module: str) -> Mapping[str, Registration] | None:
    """The ``REPLIES`` of ``module``, or None if there is no such module."""
    try:
        replies = importlib.import_module(module)
    except ModuleNotFoundError as error:
        if error.name != module:
            raise
        return None
    return cast("Mapping[str, Registration]", replies.REPLIES)


def replies_for(module: str, name: str | None) -> Registration | None:
    """The registration of the block named ``name`` in ``module``; None if it has none."""
    if name is None:
        return None
    replies = replies_in(module)
    return None if replies is None else replies.get(name)


def stale_replies(walks: Mapping[str, Walk]) -> dict[str, list[str]]:
    """The ``REPLIES`` keys naming no block of their file, by path.

    ``HttpMock`` doesn't fail on a reply nothing used, so a removed block's key would linger.
    """
    stale: dict[str, list[str]] = {}
    for path, walked in walks.items():
        names = {block.name for block in walked.blocks}
        if extra := sorted(set(replies_in(replies_module(path)) or {}) - names):
            stale[path] = extra
    return stale


class BlockStream(ScriptedStream):
    """The quote stream's server end for one block; it knows whether the block scripted it."""

    def __init__(self) -> None:
        """Start unscripted."""
        super().__init__()
        self.scripted = False

    def refuse(self, status: int, *, json: Any = None) -> None:
        """Answer every later opening with ``status`` and the JSON body ``json``."""
        self.scripted = True
        super().refuse(status, json=json)

    def text(self, *messages: str, last: bool = False) -> None:
        """Send each message as one text frame, in order."""
        self.scripted = True
        super().text(*messages, last=last)

    def binary(self, data: bytes) -> None:
        """Send ``data`` as one binary frame."""
        self.scripted = True
        super().binary(data)

    def close(self, code: int, reason: str = "") -> None:
        """Send a close frame with ``code`` and ``reason``."""
        self.scripted = True
        super().close(code, reason)

    def fail(self) -> None:
        """End the stream as a dropped connection does, a transport failure."""
        self.scripted = True
        super().fail()

    def takes(self, request: httpx2.Request) -> bool:
        """Whether ``request`` opens a WebSocket this stream was scripted to answer."""
        return self.scripted and request.headers.get("Upgrade", "").lower() == "websocket"

    def open(self, request: httpx2.Request, *, asynchronous: bool) -> httpx2.Response:
        """Answer the opening ``request``, as ``build_client``'s stream route does."""
        return self._answer(request, asynchronous=asynchronous)


def _route_openings(patch: pytest.MonkeyPatch, http: HttpMock, stream: BlockStream) -> None:
    # An opening the block's replies didn't script goes to the suite mock, which fails it at
    # once as unmatched, so no block waits out the stream's bound on the wall clock.
    def handle_request(_: httpx2.HTTPTransport, request: httpx2.Request) -> httpx2.Response:
        if stream.takes(request):
            return stream.open(request, asynchronous=False)
        return http.handle(request)

    async def handle_async_request(
        _: httpx2.AsyncHTTPTransport, request: httpx2.Request
    ) -> httpx2.Response:
        if stream.takes(request):
            return stream.open(request, asynchronous=True)
        await request.aread()
        return http.handle(request)

    patch.setattr(httpx2.HTTPTransport, "handle_request", handle_request)
    patch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", handle_async_request)


def _restore_handlers(logger: logging.Logger, saved: list[logging.Handler]) -> None:
    for handler in logger.handlers:
        if handler not in saved:
            handler.close()
    logger.handlers[:] = saved


def _prompted_password(prompt: str = "Password: ", stream: TextIO | None = None) -> str:
    return PROMPTED_PASSWORD


def run_block(block: Block, http: HttpMock) -> None:
    """Register the block's replies, run it, then put back the state it changed.

    Its replies get the suite mock and a fresh stream; while it runs, a WebSocket opening
    on a default transport reaches that stream if the replies scripted it, and a password
    prompt is answered with ``PROMPTED_PASSWORD``. A prompt for the username is not answered:
    every program passes it, so a block that asks for it fails instead of waiting.
    """
    root = logging.getLogger()
    library = logging.getLogger(LIBRARY_LOGGER)
    root_handlers, root_level = list(root.handlers), root.level
    library_handlers = list(library.handlers)
    library_level, library_propagate, library_disabled = (
        library.level,
        library.propagate,
        library.disabled,
    )
    disable = logging.root.manager.disable
    patches = pytest.MonkeyPatch()
    try:
        stream = BlockStream()
        registration = replies_for(replies_module(block.path), block.name)
        if registration is not None:
            registration(http, stream)
        _route_openings(patches, http, stream)
        patches.setattr(getpass, "getpass", _prompted_password)
        code = compile(block.text, block.filename, "exec")
        exec(code, {"__name__": "__main__"})  # noqa: S102 -- runs a published example exactly as written
    finally:
        patches.undo()
        _restore_handlers(root, root_handlers)
        _restore_handlers(library, library_handlers)
        root.setLevel(root_level)
        library.setLevel(library_level)
        library.propagate = library_propagate
        library.disabled = library_disabled
        logging.disable(disable)
        asyncio.set_event_loop(None)
