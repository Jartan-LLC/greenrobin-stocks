"""Each ``Client`` session method's docstring matches its ``AsyncClient`` twin's.

The two are written out in full, so an edit to one leaves the other behind unless this
fails. Only the paragraphs listed in ``ASYNC_ONLY`` may differ.
"""

import inspect

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._sessions import SyncMethods

pytestmark = pytest.mark.unit

METHODS = sorted(name for name in vars(SyncMethods) if not name.startswith("_"))

# The opening words of each paragraph only the coroutine's docstring has.
ASYNC_ONLY = {"login": "A terminal prompt (the username, the password or the code) waits"}


def paragraphs(doc: str) -> list[str]:
    return doc.split("\n\n")


@pytest.mark.parametrize("name", METHODS)
def test_the_two_clients_document_each_session_method_alike(name: str) -> None:
    sync_doc = inspect.getdoc(getattr(Client, name)) or ""
    async_paragraphs = paragraphs(inspect.getdoc(getattr(AsyncClient, name)) or "")
    opening = ASYNC_ONLY.get(name)
    if opening is not None:
        only = [p for p in async_paragraphs if p.startswith(opening)]
        assert len(only) == 1, f"{name}'s async-only paragraph is missing or repeated"
        async_paragraphs.remove(only[0])

    assert sync_doc
    assert "\n\n".join(async_paragraphs) == sync_doc
