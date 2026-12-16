"""Each public ``AsyncClient`` method's docstring equals its ``Client`` twin's.

The two are written out in full, so an edit to one can leave the other behind; this test
catches it. The methods are read from ``Client`` when the test runs, so a method an area adds
is held to its twin with no edit here; ``tests/client/test_surface.py`` checks that both
clients have the same methods.
"""

import inspect

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.client.surface import handed_over, package_owned

pytestmark = pytest.mark.unit

# The constructors are compared on their own, below.
METHODS = [name for name in handed_over(Client, owned=package_owned) if name != "__init__"]
# Each constructor's ``http_client`` entry names its own client's httpx2 class.
HTTPX2_CLASS = {Client: "httpx2.Client", AsyncClient: "httpx2.AsyncClient"}

# The methods whose coroutine behaves differently, each with the opening words of the
# paragraphs that say how: Client's, then AsyncClient's, the two at one position read as a
# pair. Every other paragraph is equal.
ASYNC_DIFFERENCES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # A terminal prompt waits in a worker thread, which cancelling the coroutine can't stop.
    "login": ((), ("A terminal prompt",)),
    # The async stream is read with ``async for`` and closed with ``aclose()`` from any task,
    # and a caller's httpx2 client closed directly cuts it; the sync stream blocks its thread,
    # and its read can stay blocked then.
    "stream_quotes": (
        ("Iterating the stream", "Stop the stream"),
        ("Awaiting the call", "Stop the stream"),
    ),
    # A caller's httpx2 client closed directly cuts an async stream's connection, as the
    # ``stream_quotes`` pair says; a sync stream's read can stay blocked then.
    "close": (("The streams are closed also",), ("The streams are closed also",)),
    # The httpx2 example awaits the signing call on the async client.
    "sign_crypto_api_request": (
        ("    request = http.build_request",),
        ("    request = http.build_request",),
    ),
}


def marked(cls: type, name: str, openings: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """The method's paragraphs with each listed one replaced by its marker, and the listed ones.

    Each opening must start exactly one paragraph. The marker of the ``i``-th opening's
    paragraph is ``<listed i>``, so a listed paragraph keeps its place in a comparison.
    """
    paragraphs = (inspect.getdoc(getattr(cls, name)) or "").split("\n\n")
    listed: list[str] = []
    for index, opening in enumerate(openings):
        found = [i for i, paragraph in enumerate(paragraphs) if paragraph.startswith(opening)]
        assert len(found) == 1, f"{cls.__name__}.{name}: {opening!r} opens {len(found)} paragraphs"
        listed.append(paragraphs[found[0]])
        paragraphs[found[0]] = f"<listed {index}>"
    return paragraphs, listed


@pytest.mark.parametrize("name", [name for name in METHODS if name not in ASYNC_DIFFERENCES])
def test_each_async_method_has_its_twins_docstring(name: str):
    doc = inspect.getdoc(getattr(Client, name))

    assert doc, f"Client.{name} has no docstring"
    assert inspect.getdoc(getattr(AsyncClient, name)) == doc


@pytest.mark.parametrize("name", list(ASYNC_DIFFERENCES))
def test_an_async_difference_is_only_in_its_listed_paragraphs(name: str):
    sync_openings, async_openings = ASYNC_DIFFERENCES[name]

    sync_marked, sync_listed = marked(Client, name, sync_openings)
    async_marked, async_listed = marked(AsyncClient, name, async_openings)
    # A paragraph only one client lists has no place on the other to be compared with, so
    # its marker is left out. Should the other client gain that text, its unlisted paragraphs
    # would no longer match, and the equality check below fails.
    paired = min(len(sync_openings), len(async_openings))
    unpaired = {
        f"<listed {i}>" for i in range(paired, max(len(sync_openings), len(async_openings)))
    }

    assert inspect.getdoc(getattr(Client, name)), f"Client.{name} has no docstring"
    assert [p for p in async_marked if p not in unpaired] == [
        p for p in sync_marked if p not in unpaired
    ]
    # A listed pair that reads the same on both clients no longer needs the exception.
    for sync_paragraph, async_paragraph in zip(sync_listed, async_listed, strict=False):
        assert sync_paragraph != async_paragraph, f"{name}: {sync_paragraph[:40]!r} reads the same"


def test_the_constructors_differ_only_in_their_httpx2_class():
    sync, coroutine = (
        (inspect.getdoc(cls.__init__) or "").replace(HTTPX2_CLASS[cls], "<httpx2 class>")
        for cls in (Client, AsyncClient)
    )

    assert sync, "Client.__init__ has no docstring"
    assert coroutine == sync


def test_each_listed_difference_is_a_public_method():
    assert set(ASYNC_DIFFERENCES) <= set(METHODS)


# The number of shared paragraphs before each method's AsyncClient-only paragraph, the one
# its ``ASYNC_DIFFERENCES`` entry lists for AsyncClient alone.
ASYNC_ONLY_AT = {"login": 2}


def async_only_at(sync_doc: str, async_doc: str, opening: str, index: int) -> bool:
    """Whether ``async_doc`` is ``sync_doc`` with one paragraph, opening ``opening``, at ``index``."""
    async_paragraphs = async_doc.split("\n\n")
    found = [i for i, paragraph in enumerate(async_paragraphs) if paragraph.startswith(opening)]
    if found != [index]:
        return False
    del async_paragraphs[index]
    return async_paragraphs == sync_doc.split("\n\n")


def _async_only_opening(name: str) -> str:
    sync_openings, async_openings = ASYNC_DIFFERENCES[name]
    return async_openings[len(sync_openings)]


@pytest.mark.parametrize("name", list(ASYNC_ONLY_AT))
def test_each_async_only_paragraph_keeps_its_place(name: str):
    sync_doc = inspect.getdoc(getattr(Client, name)) or ""
    async_doc = inspect.getdoc(getattr(AsyncClient, name)) or ""

    assert async_only_at(sync_doc, async_doc, _async_only_opening(name), ASYNC_ONLY_AT[name])


@pytest.mark.parametrize(
    "to",
    [
        pytest.param(1, id="ahead-of-the-paragraph-before-it"),
        pytest.param(None, id="after-raises"),
    ],
)
def test_the_position_check_fails_on_a_moved_paragraph(to: int | None):
    sync_doc = inspect.getdoc(Client.login) or ""
    paragraphs = (inspect.getdoc(AsyncClient.login) or "").split("\n\n")
    at = ASYNC_ONLY_AT["login"]
    moved = list(paragraphs)
    moved.insert(len(moved) if to is None else to, moved.pop(at))

    assert moved != paragraphs
    assert not async_only_at(sync_doc, "\n\n".join(moved), _async_only_opening("login"), at)
