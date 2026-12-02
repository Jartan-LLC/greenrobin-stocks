"""Payloads, registrations and synthetic values for the account documents tests.

The document payloads are copies of the committed page under ``fixtures/``, with made-up
ids, account numbers and types put over its values; the downloaded PDFs are synthetic
bytes. The account listing every document read starts with is the selection tests' copied
listing, renumbered. The URLs are written out here, apart from the library's own, so a test
pins the URL a call sends to.
"""

import copy
import json
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
)
from tests.accounts.selection import support as selection
from tests.conftest import API, HttpMock

FIXTURES = Path(__file__).parent / "fixtures"

DOCUMENTS_URL = f"{API}/documents/"

ACCOUNT_A = "123456789"
ACCOUNT_B = "987654321"
# A synthetic account number holding letters, for the letter-case comparison.
ACCOUNT_LETTERS = "5QR90001"

# The account listing's request, as ``sent`` writes it.
LISTING = f"GET {selection.ACCOUNTS}?default_to_all_accounts=true&include_multiple_individual=true"

ID_1 = "d0c00000-0000-4000-8000-000000000001"
ID_2 = "d0c00000-0000-4000-8000-000000000002"
ID_3 = "d0c00000-0000-4000-8000-000000000003"
ID_4 = "d0c00000-0000-4000-8000-000000000004"

# A field set to REMOVED is left out of the payload.
REMOVED: Any = object()

# How a download can fail: never a status the request path resends
# or retries (401, 429, 503).
DOWNLOAD_FAILURES: list[Any] = [
    pytest.param(({"status": 403, "body": "synthetic"}, RequestRefusedError), id="403"),
    pytest.param(({"status": 404, "body": "synthetic"}, RequestRefusedError), id="404"),
    pytest.param(({"status": 500, "body": "synthetic"}, RequestRefusedError), id="500"),
    pytest.param(
        ({"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError), id="timeout"
    ),
    pytest.param(({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError), id="connect"),
]
# Each failure: the mock's reply, and the request path's class the call raises.
Failure = tuple[dict[str, Any], type[RequestFailedError]]

# Download URLs the session's token must never be sent to, each with {id} for a document id.
OFF_HOST_URLS: list[Any] = [
    pytest.param("https://example.com/documents/{id}/download/", id="other-host"),
    pytest.param(
        "https://api.robinhood.com.example.com/documents/{id}/download/", id="lookalike-host"
    ),
    pytest.param("https://api.robinhood.com@example.com/documents/{id}/download/", id="userinfo"),
    pytest.param("http://api.robinhood.com/documents/{id}/download/", id="http"),
    pytest.param("https://[::1/documents/{id}/download/", id="unparsable"),
]


def fixture_page() -> dict[str, Any]:
    """The committed document page, as a fresh copy."""
    return json.loads((FIXTURES / "get_documents" / "001.json").read_text())


# The account the committed document names, read from the fixture.
RECORDED_ACCOUNT: str = fixture_page()["results"][0]["account"].split("/")[-2]


def answer_listing(http: HttpMock, *numbers: str) -> None:
    """Answer the account listing with one entry per number, the first marked as the default."""
    default, other, _ = selection.entries()
    entries = [
        selection.renumbered(default if index == 0 else other, number)
        for index, number in enumerate(numbers)
    ]
    http.get(selection.ACCOUNTS, query=selection.LISTING_QUERY, json=selection.page(*entries))


def account_url(number: str) -> str:
    """The URL of an account, as a document's ``account`` field holds it."""
    return f"{API}/accounts/{number}/"


def download_url(document_id: str) -> str:
    """The download URL of a document, as Robinhood writes it."""
    return f"{API}/documents/{document_id}/download/"


def document(
    document_id: str = ID_1, *, account: str = ACCOUNT_A, **overrides: Any
) -> dict[str, Any]:
    """The committed document with a synthetic id, account and any field overridden.

    Args:
        document_id: The id; ``url`` and ``download_url`` follow it.
        account: The account number its ``account`` URL ends in.
        **overrides: Fields to set; ``REMOVED`` leaves one out.
    """
    item: dict[str, Any] = copy.deepcopy(fixture_page()["results"][0])
    item["id"] = document_id
    item["url"] = f"{API}/documents/{document_id}/"
    item["download_url"] = download_url(document_id)
    item["account"] = account_url(account)
    for key, value in overrides.items():
        if value is REMOVED:
            item.pop(key, None)
        else:
            item[key] = value
    return item


def page(results: list[dict[str, Any]], next_link: str | None = None) -> dict[str, Any]:
    """A page of documents in the committed shape."""
    return {"next": next_link, "previous": None, "results": results}


def page_link(number: int) -> str:
    """The ``next`` link to page ``number`` of the list."""
    return f"{DOCUMENTS_URL}?cursor={number}"


def register_pages(
    http: HttpMock, *pages: list[dict[str, Any]], listed: tuple[str, ...] = (ACCOUNT_A,)
) -> None:
    """Register the listing of ``listed``, then the list's pages, each linking to the next.

    The listing's first number is its default; an empty ``listed`` registers no listing.
    """
    if listed:
        answer_listing(http, *listed)
    for index, results in enumerate(pages, start=1):
        following = page_link(index + 1) if index < len(pages) else None
        query = {} if index == 1 else {"cursor": str(index)}
        http.get(DOCUMENTS_URL, query=query, json=page(results, following))


def pdf(marker: str) -> bytes:
    """Synthetic PDF bytes, told apart by ``marker``."""
    return b"%PDF-1.4 synthetic " + marker.encode()


def sent(http: HttpMock) -> list[str]:
    """Every request the mock received, as ``METHOD URL``, in order."""
    return [f"{call.request.method} {call.request.url}" for call in http.calls]


def files_under(root: Path) -> list[str]:
    """Every file and directory under ``root``, as sorted POSIX paths relative to it."""
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))
