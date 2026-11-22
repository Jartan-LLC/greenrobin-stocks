"""The document routines: the list read, one document's download, every document's download.

Each is a routine over a client's ``ClientState``. It checks its inputs at its top, before
its first request, then sends through the request path, which raises every failure. No
routine catches, logs or remembers anything; a save runs only after its file's bytes.

A download URL, the caller's or a document's, is requested only when the request path's
``is_robinhood_url`` accepts it, so the session's ``Authorization`` header never reaches
another host.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from greenrobin_stocks._accounts import check_account_number
from greenrobin_stocks._core import ClientState, Routine, blocking
from greenrobin_stocks._documents._account_documents.files import (
    all_documents_name,
    directory_or_default,
    name_from_url,
    pdf_file,
    saver,
)
from greenrobin_stocks._documents._account_documents.models import Document
from greenrobin_stocks._documents._keys import read_key
from greenrobin_stocks._documents._paths import check_directory, is_inside
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import (
    IncompleteResponseError,
    JSONValue,
    UnexpectedResponseError,
    is_robinhood_link,
    paginate,
    read_document,
)

DOCUMENTS_URL = "https://api.robinhood.com/documents/"


def list_documents(state: ClientState, *, account_number: str | None) -> Routine[list[Document]]:
    """Read every document, or only those of ``account_number``, from every page.

    Only the documents returned are built, as :func:`_account_items` keeps them.

    Raises:
        TypeError: ``account_number`` isn't a ``str`` or ``None``; nothing is sent.
        ValueError: ``account_number`` is empty or holds anything but ASCII letters and
            digits; nothing is sent.
        UnexpectedResponseError: As ``_account_of`` raises it.
    """
    _check_account_number(account_number)
    items = yield from _account_items(state, account_number)
    return [build(Document, item) for _, item in items]


def _account_items(
    state: ClientState, account_number: str | None
) -> Routine[list[tuple[int, JSONValue]]]:
    """Read every document's record, or those whose ``account`` ends in ``account_number``.

    Each record comes with its position in Robinhood's list, counted over every page before
    any record is left out. Each record's ``account`` is read by ``Document``'s rule before
    the record is kept, so a record of another account is never built, and one whose
    ``account`` can't be read raises rather than drop out.

    Raises:
        UnreadableFieldError: Given ``account_number``, a record isn't an object or its
            ``account`` isn't text.
        UnexpectedResponseError: As ``_account_of`` raises it.
    """
    items = yield from paginate(state, DOCUMENTS_URL)
    return [
        (position, item)
        for position, item in enumerate(items)
        if account_number is None or _account_of(item) == account_number
    ]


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
        ValueError: An empty input, a ``url`` that isn't ``https`` on a Robinhood host, no
            ``name`` and nothing in ``url`` to name the file from, or a name ending in a
            separator or with a root, a drive or a ``..`` part; nothing is sent.
    """
    _check_text("url", url)
    _check_robinhood_url(url)
    _check_name(name)
    _check_dirpath(dirpath)
    if name is None:
        file_name = pdf_file("the name taken from url", name_from_url(url))
    else:
        file_name = pdf_file("name", name)
    file = directory_or_default(dirpath) / file_name
    content = yield from read_document(state, url)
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
        ValueError: An empty ``dirpath``, or an ``account_number`` that is empty or holds
            anything but ASCII letters and digits, before any request.
        IncompleteResponseError: A kept document lacks a field its file needs, before any
            download.
        UnexpectedResponseError: A kept document's ``download_url`` isn't ``https`` on a
            Robinhood host, or its ``type`` gives a file name with a ``..`` part, or, given
            ``account_number``, a document's ``account`` isn't a URL that can be read, before
            any download.
    """
    _check_optional_text("doctype", doctype)
    _check_dirpath(dirpath)
    _check_account_number(account_number)
    folder = directory_or_default(dirpath)
    listed = yield from _account_items(state, account_number)
    saved: list[Path] = []
    for item in _saveable(listed, doctype):
        content = yield from read_document(state, item.download_url)
        saved.append((yield from blocking(saver(folder / item.name, content))))
    return saved


@dataclass(frozen=True)
class _Saveable:
    """A checked document's download URL and the file name it is saved under."""

    download_url: str
    name: Path


def _saveable(listed: list[tuple[int, JSONValue]], doctype: str | None) -> list[_Saveable]:
    """Build and check every kept document before the first download, and return them in order.

    Given ``doctype``, each record's ``type`` is read by ``Document``'s rule and only the
    records of that type are built, so a record of another type stops nothing; one whose
    ``type`` can't be read raises. Every kept record is built before the first is checked.
    Each record comes with its position in Robinhood's list, which names it when its id is
    absent.

    Raises:
        UnreadableFieldError: A record's ``type`` can't be read, or a kept record holds a
            value a field can't read.
        IncompleteResponseError: As ``_checked`` raises it, for the first kept document
            that fails.
        UnexpectedResponseError: As ``_checked`` raises it.
    """
    kept = [
        (position, build(Document, item))
        for position, item in listed
        if doctype is None or read_key(Document, item, "type") == doctype
    ]
    return [_checked(position, document) for position, document in kept]


def _checked(position: int, document: Document) -> _Saveable:
    """Return ``document``'s download URL and file name, checking the fields they need in order.

    Raises:
        IncompleteResponseError: ``id``, ``type``, ``created_at`` or ``download_url`` is
            absent; its subject is the document's id, or ``documents[<position>]``, its
            place in Robinhood's list, when the id is absent.
        UnexpectedResponseError: ``download_url`` isn't ``https`` on a Robinhood host, or
            the file name built from ``type`` has a ``..`` part; the error's ``body`` is the
            document's record, and its message doesn't echo the name. The name starts with
            the date, so a ``type`` can't give it a root or a drive.
    """
    if document.id is None:
        raise IncompleteResponseError("id", subject=f"documents[{position}]")
    if document.type is None:
        raise IncompleteResponseError("type", subject=document.id)
    if document.created_at is None:
        raise IncompleteResponseError("created_at", subject=document.id)
    if document.download_url is None:
        raise IncompleteResponseError("download_url", subject=document.id)
    if not is_robinhood_link(document.download_url):
        raise _bad_record(
            document, "a document's download_url isn't an https URL on robinhood.com or a subdomain"
        )
    name = Path(all_documents_name(document.created_at.date(), document.type, document.id))
    if not is_inside(name):
        raise _bad_record(document, "a document's type gives a file name with a '..' part")
    return _Saveable(document.download_url, name)


def _bad_record(document: Document, detail: str) -> UnexpectedResponseError:
    """The error for a listed document that can't be saved safely, with its record as ``body``."""
    return UnexpectedResponseError(
        method="GET", url=DOCUMENTS_URL, body=document.raw, detail=detail
    )


def _account_of(item: JSONValue) -> str | None:
    """The account number a document record's ``account`` URL ends in, or ``None``.

    Raises:
        UnreadableFieldError: ``item`` isn't an object, or its ``account`` isn't text.
        UnexpectedResponseError: Its ``account`` isn't a URL ``urlsplit`` can read, such as
            one with an unclosed ``[``; the error's ``body`` is the record, and its message
            doesn't echo the value.
    """
    account = read_key(Document, item, "account")
    if account is None:
        return None
    try:
        path = urlsplit(account).path
    except ValueError as error:
        raise UnexpectedResponseError(
            method="GET",
            url=DOCUMENTS_URL,
            body=item,
            detail="a document's account isn't a URL that can be read",
        ) from error
    segments = [segment for segment in path.split("/") if segment]
    return segments[-1] if segments else None


def _check_text(parameter: str, value: object) -> None:
    if not isinstance(value, str):
        msg = f"{parameter} must be a str, not {type(value).__name__}"
        raise TypeError(msg)
    if not value:
        msg = f"{parameter} must not be empty"
        raise ValueError(msg)


def _check_robinhood_url(url: str) -> None:
    if not is_robinhood_link(url):
        msg = "url must be an https URL on robinhood.com or a subdomain"
        raise ValueError(msg)


def _check_optional_text(parameter: str, value: object) -> None:
    if value is not None and not isinstance(value, str):
        msg = f"{parameter} must be a str or None, not {type(value).__name__}"
        raise TypeError(msg)


def _check_account_number(account_number: object) -> None:
    _check_optional_text("account_number", account_number)
    if account_number is not None:
        check_account_number(account_number)


def _check_name(name: object) -> None:
    _check_optional_text("name", name)
    if name == "":
        msg = "name must not be empty"
        raise ValueError(msg)


def _check_dirpath(dirpath: object) -> None:
    if dirpath is not None:
        check_directory("dirpath", dirpath)
