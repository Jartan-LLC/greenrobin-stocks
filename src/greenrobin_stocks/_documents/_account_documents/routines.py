"""The document routines: the list read, one document's download, every document's download.

Each is a routine over a client's ``ClientState``. It checks its inputs at its top, before
its first request, then sends through the request path, which raises every failure. No
routine catches, logs or remembers anything; a save runs only after its file's bytes.
"""

import datetime
import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

from greenrobin_stocks._core import ClientState, Routine, blocking
from greenrobin_stocks._documents._account_documents.files import (
    all_documents_name,
    directory,
    name_from_url,
    pdf_name,
    saver,
)
from greenrobin_stocks._documents._account_documents.models import Document
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import paginate, request_document

DOCUMENTS_URL = "https://api.robinhood.com/documents/"


def list_documents(state: ClientState, *, account_number: str | None) -> Routine[list[Document]]:
    """Read every document, or only those of ``account_number``, from every page.

    Raises:
        TypeError: ``account_number`` isn't a ``str`` or ``None``; nothing is sent.
    """
    _check_optional_text("account_number", account_number)
    items = yield from paginate(state, DOCUMENTS_URL)
    documents = [build(Document, item) for item in items]
    if account_number is None:
        return documents
    return [document for document in documents if _account_of(document) == account_number]


def download_one(
    state: ClientState,
    url: str,
    *,
    name: str | None,
    dirpath: str | os.PathLike[str] | None,
) -> Routine[Path]:
    """Save the document at ``url`` as ``<name>.pdf`` in ``dirpath`` and return its path.

    Raises:
        TypeError: An input of the wrong type; nothing is sent.
        ValueError: An empty input, or no ``name`` and nothing in ``url`` to name the file
            from; nothing is sent.
    """
    _check_text("url", url)
    _check_name(name)
    _check_dirpath(dirpath)
    file = directory(dirpath) / pdf_name(name if name is not None else name_from_url(url))
    content = yield from request_document(state, url)
    return (yield from blocking(saver(file, content)))


def download_all(
    state: ClientState,
    *,
    doctype: str | None,
    dirpath: str | os.PathLike[str] | None,
    account_number: str | None,
) -> Routine[list[Path]]:
    """Save every document, or those of ``doctype`` and ``account_number``, in ``dirpath``.

    The documents are downloaded one at a time in list order; the first failure
    propagates, and the files saved before it stay.

    Raises:
        TypeError: An input of the wrong type; nothing is sent.
        ValueError: An empty ``dirpath``, before any request; or a kept document lacking a
            field its file needs, or whose ``type`` would place the file elsewhere, before
            any download.
    """
    _check_optional_text("doctype", doctype)
    _check_dirpath(dirpath)
    _check_optional_text("account_number", account_number)
    folder = directory(dirpath)
    listed = yield from list_documents(state, account_number=account_number)
    saved: list[Path] = []
    for item in _saveable(listed, doctype):
        content = yield from request_document(state, item.download_url)
        file = folder / all_documents_name(item.created.date(), item.type, item.id)
        saved.append((yield from blocking(saver(file, content))))
    return saved


@dataclass(frozen=True)
class _Saveable:
    """A document with every field its download and file name need."""

    id: str
    type: str
    created: datetime.datetime
    download_url: str


def _saveable(listed: list[Document], doctype: str | None) -> list[_Saveable]:
    """Check every kept document before the first download, and return them in order.

    Raises:
        ValueError: As ``_checked`` raises it, for the first kept document that fails.
    """
    return [
        _checked(position, document)
        for position, document in enumerate(listed)
        if doctype is None or document.type == doctype
    ]


def _checked(position: int, document: Document) -> _Saveable:
    """Return the fields ``document``'s download and file name need, checked in that order.

    Raises:
        ValueError: ``id``, ``type``, ``created_at`` or ``download_url`` is absent, named
            with the document's id, or with its ``position`` when the id is absent; or
            ``type`` holds ``/``, a backslash or ``..``.
    """
    if document.id is None:
        msg = f"documents[{position}] has no id"
        raise ValueError(msg)
    place = f"document {document.id}"
    if document.type is None:
        msg = f"{place} has no type"
        raise ValueError(msg)
    if document.created_at is None:
        msg = f"{place} has no created_at"
        raise ValueError(msg)
    if document.download_url is None:
        msg = f"{place} has no download_url"
        raise ValueError(msg)
    if any(part in document.type for part in ("/", "\\", "..")):
        msg = (
            f"{place}: its type field holds '/', '\\' or '..', "
            "which would place its file outside dirpath"
        )
        raise ValueError(msg)
    return _Saveable(document.id, document.type, document.created_at, document.download_url)


def _account_of(document: Document) -> str | None:
    """The account number a document's ``account`` URL ends in, or ``None``."""
    if document.account is None:
        return None
    segments = [segment for segment in urlsplit(document.account).path.split("/") if segment]
    return segments[-1] if segments else None


def _check_text(parameter: str, value: object) -> None:
    if not isinstance(value, str):
        msg = f"{parameter} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    if not value:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)


def _check_optional_text(parameter: str, value: object) -> None:
    if value is not None and not isinstance(value, str):
        msg = f"{parameter} must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)


def _check_name(name: object) -> None:
    _check_optional_text("name", name)
    if name == "":
        msg = "name must not be empty"
        raise ValueError(msg)


def _check_dirpath(dirpath: object) -> None:
    if dirpath is None:
        return
    kind = type(dirpath).__name__
    path: object = dirpath
    if isinstance(dirpath, os.PathLike):
        # Its __fspath__ may return bytes too, which the check below refuses.
        path = cast("os.PathLike[str]", dirpath).__fspath__()
    if not isinstance(path, str):
        msg = f"dirpath must be a str or an os.PathLike of str, not {kind}"
        raise TypeError(msg)
    if not path:
        msg = "dirpath must not be empty"
        raise ValueError(msg)
