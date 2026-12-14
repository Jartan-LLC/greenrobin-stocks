"""Run every Python block of the README and of each canonical docs page against mocked replies.

``tests/examples/runner.py`` finds the blocks and runs them. Each block is a test named
``<path>-<name>``, ``<name>`` the second word of its fence's info string, and runs as written
in a fresh namespace with ``tests.examples.replies.<module>``'s ``REPLIES[<name>]``.
"""

import pytest

from tests.conftest import HttpMock
from tests.examples.runner import (
    PAGES,
    PROJECT_ROOT,
    Block,
    collect,
    duplicate_names,
    project_walks,
    run_block,
    stale_replies,
    unmatched_replies,
    unrun_python_fences,
)

WALKS = project_walks()
BLOCKS = collect(WALKS)


@pytest.mark.parametrize("block", BLOCKS, ids=[block.test_id for block in BLOCKS])
def test_example(block: Block, http: HttpMock) -> None:
    run_block(block, http)


def test_the_pages_have_runnable_blocks_and_the_readme_none() -> None:
    # With no blocks, test_example is reported as skipped rather than failed. The README's
    # quick start points to the getting-started page, which holds the first program.
    paths = {block.path for block in BLOCKS}

    assert "README.md" not in paths
    assert any(path.startswith(f"{PAGES}/") for path in paths)


def test_every_runnable_block_has_a_name() -> None:
    # An unnamed block gets no replies, so its first request would fail as unmatched.
    unnamed = [block.test_id for block in BLOCKS if block.name is None]

    assert not unnamed, f"runnable blocks with no name in their fence: {unnamed}"


def test_no_file_names_two_blocks_alike() -> None:
    duplicates = duplicate_names(WALKS)

    assert not duplicates, f"block names used twice in one file: {duplicates}"


def test_every_replies_key_names_a_block() -> None:
    stale = stale_replies(WALKS)

    assert not stale, f"REPLIES keys with no block: {stale}"


def test_every_replies_module_names_a_file() -> None:
    # A module whose README or page is gone is never imported, so nothing else would notice it.
    unmatched = unmatched_replies(PROJECT_ROOT)

    assert not unmatched, f"replies modules with no README or page: {unmatched}"


def test_no_published_python_block_is_left_unrun() -> None:
    unrun = unrun_python_fences(WALKS)

    assert not unrun, f"Python blocks that don't run; fence them `python`: {unrun}"
