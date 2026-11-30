"""Each public ``AsyncClient`` method's docstring equals its ``Client`` twin's.

The two are written out in full, so an edit to one leaves the other behind unless this
fails. The methods are read from ``Client`` when the test runs, so a method an area adds
is held to its twin with no edit here; ``tests/client/test_surface.py`` checks that both
clients have the same methods.
"""

import inspect

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.client.surface import handed_over, package_owned

pytestmark = pytest.mark.unit

# Each constructor's ``http_client`` names its own client's httpx2 class.
METHODS = [name for name in handed_over(Client, owned=package_owned) if name != "__init__"]

# The methods whose coroutine behaves differently, each with the opening words of the
# paragraphs that say how: Client's, then AsyncClient's, the two at one position read as a
# pair. Every other paragraph is equal.
ASYNC_DIFFERENCES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # A terminal prompt waits in a worker thread, which cancelling the coroutine can't stop.
    "login": ((), ("A terminal prompt",)),
    # The async stream is read with ``async for`` and closed with ``aclose()`` from any task,
    # and closing the client cuts it; the sync stream blocks its thread and outlives the client.
    "stream_quotes": (
        ("Iterating the stream", "Stop the stream"),
        ("Awaiting the call", "Stop the stream"),
    ),
}


def split_out(cls: type, name: str, openings: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """The method's paragraphs that open with none of ``openings``, and those that do.

    Each opening must start exactly one paragraph.
    """
    paragraphs = (inspect.getdoc(getattr(cls, name)) or "").split("\n\n")
    listed: list[str] = []
    for opening in openings:
        found = [p for p in paragraphs if p.startswith(opening)]
        assert len(found) == 1, f"{cls.__name__}.{name}: {opening!r} opens {len(found)} paragraphs"
        listed.append(found[0])
    return [p for p in paragraphs if p not in listed], listed


@pytest.mark.parametrize("name", [name for name in METHODS if name not in ASYNC_DIFFERENCES])
def test_each_async_method_has_its_twins_docstring(name: str):
    doc = inspect.getdoc(getattr(Client, name))

    assert doc, f"Client.{name} has no docstring"
    assert inspect.getdoc(getattr(AsyncClient, name)) == doc


@pytest.mark.parametrize("name", list(ASYNC_DIFFERENCES))
def test_an_async_difference_is_only_in_its_listed_paragraphs(name: str):
    sync_openings, async_openings = ASYNC_DIFFERENCES[name]

    sync_rest, sync_listed = split_out(Client, name, sync_openings)
    async_rest, async_listed = split_out(AsyncClient, name, async_openings)

    assert inspect.getdoc(getattr(Client, name)), f"Client.{name} has no docstring"
    assert async_rest == sync_rest
    # A listed pair that reads the same on both clients no longer needs the exception. A
    # paragraph only one client lists has no pair; were it on both, the rest would differ.
    for sync_paragraph, async_paragraph in zip(sync_listed, async_listed, strict=False):
        assert sync_paragraph != async_paragraph, f"{name}: {sync_paragraph[:40]!r} reads the same"


def test_each_listed_difference_is_a_public_method():
    assert set(ASYNC_DIFFERENCES) <= set(METHODS)
