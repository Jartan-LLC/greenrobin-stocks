"""Run every Python block of the README and of each canonical docs page against mocked replies.

A runnable block is a fenced block whose info string's first word is ``python``, in
``README.md`` or in a page under ``tests/examples/pages/``. Each one is a test named
``<path>-block-<N>``, ``N`` its ordinal among its file's runnable blocks, and runs as
written in a fresh namespace. Its replies come from ``tests.examples.replies.<module>``'s
``REPLIES[N]``, when there is one. The files are found from this file's location, so the
same tests run in the checkout and in the unpacked sdist.
"""

import asyncio
import importlib
import logging
import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast

import pytest

from tests.conftest import HttpMock

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PAGES = "tests/examples/pages"
REPLIES_PACKAGE = "tests.examples.replies"
LIBRARY_LOGGER = "greenrobin_stocks"

Registration = Callable[[HttpMock], None]

_OPENING_FENCE = re.compile(r"^( *)(`{3,}|~{3,})(.*)$")


@dataclass(frozen=True)
class Block:
    """One runnable block: its file's path from the project root, its ordinal and its body."""

    path: str
    number: int
    text: str

    @property
    def test_id(self) -> str:
        """The block's test id, ``<path>-block-<N>``."""
        return f"{self.path}-block-{self.number}"

    @property
    def filename(self) -> str:
        """The file name the block is compiled under, so a traceback names file and block."""
        return f"<{self.path} block {self.number}>"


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


def fenced_blocks(markdown: str) -> list[tuple[str, str]]:
    """Return each fenced block in ``markdown`` as its info string's first word and its body."""
    lines = markdown.splitlines()
    blocks: list[tuple[str, str]] = []
    index = 0
    while index < len(lines):
        opening = opening_fence(lines[index])
        index += 1
        if opening is None:
            continue
        indent, run, info = len(opening[1]), opening[2], opening[3]
        body: list[str] = []
        while index < len(lines) and not closes(lines[index], run):
            body.append(_dedent(lines[index], indent) + "\n")
            index += 1
        index += 1
        words = info.split()
        blocks.append((words[0] if words else "", "".join(body)))
    return blocks


def python_blocks(markdown: str) -> list[str]:
    """Return the body of every runnable block in ``markdown``, in file order."""
    return [body for word, body in fenced_blocks(markdown) if word == "python"]


def example_files(root: Path) -> list[Path]:
    """``README.md``, then each page under ``root``, in sorted order."""
    return [root / "README.md", *sorted((root / PAGES).glob("*.md"))]


def collect(root: Path) -> list[Block]:
    """Every runnable block under ``root``: ``README.md``'s, then each page's in sorted order."""
    blocks: list[Block] = []
    for file in example_files(root):
        if not file.is_file():
            continue
        path = file.relative_to(root).as_posix()
        texts = python_blocks(file.read_text(encoding="utf-8"))
        blocks.extend(Block(path, number, text) for number, text in enumerate(texts, start=1))
    return blocks


def replies_module(path: str) -> str:
    """The dotted name of the module holding the replies for the file at ``path``."""
    stem = "readme" if path == "README.md" else PurePosixPath(path).stem.replace("-", "_")
    return f"{REPLIES_PACKAGE}.{stem}"


def replies_in(module: str) -> Mapping[int, Registration] | None:
    """The ``REPLIES`` of ``module``, or None if there is no such module."""
    try:
        replies = importlib.import_module(module)
    except ModuleNotFoundError as error:
        if error.name != module:
            raise
        return None
    return cast("Mapping[int, Registration]", replies.REPLIES)


def replies_for(module: str, number: int) -> Registration | None:
    """Block ``number``'s registration in ``module``, or None if the module or key is absent."""
    replies = replies_in(module)
    return None if replies is None else replies.get(number)


def _restore_handlers(logger: logging.Logger, saved: list[logging.Handler]) -> None:
    for handler in logger.handlers:
        if handler not in saved:
            handler.close()
    logger.handlers[:] = saved


def run_block(block: Block, http: HttpMock) -> None:
    """Register the block's replies on ``http``, run it, then put back the state it changed."""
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
    try:
        registration = replies_for(replies_module(block.path), block.number)
        if registration is not None:
            registration(http)
        code = compile(block.text, block.filename, "exec")
        exec(code, {"__name__": "__main__"})  # noqa: S102 -- runs a published example exactly as written
    finally:
        _restore_handlers(root, root_handlers)
        _restore_handlers(library, library_handlers)
        root.setLevel(root_level)
        library.setLevel(library_level)
        library.propagate = library_propagate
        library.disabled = library_disabled
        logging.disable(disable)
        asyncio.set_event_loop(None)


BLOCKS = collect(PROJECT_ROOT)


@pytest.mark.parametrize("block", BLOCKS, ids=[block.test_id for block in BLOCKS])
def test_example(block: Block, http: HttpMock) -> None:
    run_block(block, http)


def test_the_readme_and_the_pages_have_runnable_blocks() -> None:
    # With no blocks, test_example is reported as skipped rather than failed.
    paths = {block.path for block in BLOCKS}

    assert "README.md" in paths
    assert any(path.startswith(f"{PAGES}/") for path in paths)


def test_every_replies_key_names_a_block() -> None:
    # HttpMock doesn't fail on a reply nothing used, so a removed block's key would linger.
    counts = Counter(block.path for block in BLOCKS)
    stale: dict[str, list[int]] = {}
    for file in example_files(PROJECT_ROOT):
        path = file.relative_to(PROJECT_ROOT).as_posix()
        replies = replies_in(replies_module(path)) or {}
        extra = sorted(set(replies) - set(range(1, counts[path] + 1)))
        if extra:
            stale[path] = extra

    assert not stale, f"REPLIES keys with no block: {stale}"


def test_no_published_python_block_is_left_unrun() -> None:
    # Sphinx highlights these words as Python, so a block fenced with one looks like an example
    # but doesn't run.
    python_words = {"python", "py", "py3", "python3", "pycon", "python-console"}
    unrun = [
        f"{file.relative_to(PROJECT_ROOT).as_posix()} ({word})"
        for file in example_files(PROJECT_ROOT)
        if file.is_file()
        for word, _ in fenced_blocks(file.read_text(encoding="utf-8"))
        if word != "python" and word.lower() in python_words
    ]

    assert not unrun, f"Python blocks that don't run; fence them `python`: {unrun}"
