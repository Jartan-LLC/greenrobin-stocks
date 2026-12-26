"""The document routines: the list read, one document's download, every document's download.

Each is a routine over a client's ``ClientState``. It checks its inputs at its top, before
its first request, then sends through the request path, which raises every failure. No
routine catches, logs or remembers anything; a save runs only after its file's bytes.

A download URL, the caller's or a document's, is requested only when the request path's
``is_robinhood_url`` accepts it, so the session's ``Authorization`` header never reaches
another host.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from greenrobin_stocks._accounts import (
    AccountsAsked,
    account_url_number,
    asked_account_number,
    checked_account_numbers,
    not_an_account_url,
    read_accounts_asked,
)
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
from greenrobin_stocks._inputs.path_input import check_directory
from greenrobin_stocks._inputs.text_input import check_optional_text, check_text
from greenrobin_stocks._models.base import build, set_at_construction
from greenrobin_stocks._request import (
    IncompleteResponseError,
    JSONValue,
    UnexpectedResponseError,
    is_robinhood_link,
    paginate,
    read_document,
)

DOCUMENTS_URL = "https://api.robinhood.com/documents/"
# ASCII, with no separator, ':' or '.': the type is one part of the file name, inside the folder.
_SAFE_TYPE = re.compile(r"[A-Za-z0-9_-]+", re.ASCII)


def list_documents(state: ClientState, *, account_number: object) -> Routine[list[Document]]:
    """Read the default account's documents, or those of the accounts given, from every page.

    Only the documents returned are built, as :func:`_account_items` keeps them.

    Raises:
        TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; nothing is sent.
        ValueError: A number in ``account_number`` isn't ASCII letters and digits, or the sequence
            is empty, and nothing is sent; or, after the listing read, a number isn't one of the
            listed accounts, or matches two of them only when letter case is ignored.
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
            several and marks none or several as the default.
        UnexpectedResponseError: As ``read_accounts_asked`` and ``_account_items`` raise it.
        UnreadableFieldError: As ``read_accounts_asked`` and ``_account_items`` raise it,
            or a document returned holds a value a field can't read.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    listed = yield from _account_items(state, accounts)
    return [_build_document(entry.record, accounts) for entry in listed]


def _build_document(record: JSONValue, accounts: AccountsAsked | None = None) -> Document:
    """Build a listed document, its ``account_number`` the number its ``account`` URL names.

    Given ``accounts``, the number is matched as ``asked_account_number`` matches it, so a kept
    document gets the listed spelling :func:`_account_items` matched.

    Raises:
        UnreadableFieldError: ``record`` holds a value a field can't read.
    """
    document = build(Document, record)
    number = account_url_number(document.account)
    if number is not None and accounts is not None:
        number = asked_account_number(number, accounts.asked, accounts.listed)
    set_at_construction(document, _account_number=number)
    return document


@dataclass(frozen=True)
class _Listed:
    """A listed document's record and its position in Robinhood's full list."""

    position: int
    record: JSONValue


def _account_items(state: ClientState, accounts: AccountsAsked) -> Routine[list[_Listed]]:
    """Read every document's record and keep those of the accounts asked, in their order.

    The list holds every account's documents, whatever is asked, so the accounts are kept
    here. Each record comes with its position in the full list. Only ``account`` is read from
    a record before it is kept (see ``_keys``): an absent, ``null`` or empty one leaves the
    record out, and a number is matched as ``asked_account_number`` matches it.

    Raises:
        UnreadableFieldError: A record isn't an object or its ``account`` isn't text.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or a record's ``account`` isn't empty and isn't an account URL, with the
            record as the error's ``body``.
    """
    items = yield from paginate(state, DOCUMENTS_URL)
    kept: list[tuple[int, _Listed]] = []
    for position, item in enumerate(items):
        account = read_key(Document, item, "account")
        if account is None:
            continue
        number = account_url_number(account)
        if number is None:
            raise not_an_account_url("a document", url=DOCUMENTS_URL, body=item)
        asked = asked_account_number(number, accounts.asked, accounts.listed)
        if asked is not None:
            kept.append((accounts.asked.index(asked), _Listed(position, item)))
    # One read answers every account: group by the accounts given, each in Robinhood's order.
    return [listed for _, listed in sorted(kept, key=lambda pair: pair[0])]


def download_one(
    state: ClientState,
    url: str,
    *,
    file_name: str | None,
    dir_path: str | os.PathLike[str] | None,
) -> Routine[Path]:
    """Save the document at ``url`` as ``<file_name>.pdf`` in ``dir_path`` and return its path.

    Raises:
        TypeError: An input of the wrong type; nothing is sent.
        ValueError: An empty input, a ``url`` that isn't ``https`` on a Robinhood host, no
            ``file_name`` and nothing in ``url`` to name the file from, a ``file_name`` or
            ``dir_path`` holding a NUL character, or a name ending in a separator or in ``.pdf``
            alone, with a last part that is empty, ``.`` or ``..``, or with a root, a drive or a
            ``..`` part; nothing is sent.
    """
    check_text("url", url)
    _check_robinhood_url(url)
    check_optional_text("file_name", file_name)
    _check_dir_path(dir_path)
    if file_name is None:
        pdf_path = pdf_file("the name taken from url", name_from_url(url))
    else:
        pdf_path = pdf_file("file_name", file_name)
    file = directory_or_default(dir_path) / pdf_path
    content = yield from read_document(state, url)
    return (yield from blocking(saver(file, content)))


def download_all(
    state: ClientState,
    *,
    doctype: str | None,
    dir_path: str | os.PathLike[str] | None,
    account_number: object,
) -> Routine[list[Path]]:
    """Save the asked accounts' documents, of every type or of ``doctype``, in ``dir_path``.

    The documents are downloaded one at a time in the order of the accounts given, each
    account's documents in Robinhood's order; the first failure propagates, and the files
    saved before it stay. Every input is checked before any request and every kept document
    before any download; the errors are those ``download_all_documents`` lists.
    """
    check_optional_text("doctype", doctype)
    _check_dir_path(dir_path)
    numbers = checked_account_numbers(account_number)
    folder = directory_or_default(dir_path)
    accounts = yield from read_accounts_asked(state, numbers)
    listed = yield from _account_items(state, accounts)
    saved: list[Path] = []
    for item in _downloads_to_save(listed, doctype):
        content = yield from read_document(state, item.download_url)
        saved.append((yield from blocking(saver(folder / item.name, content))))
    return saved


@dataclass(frozen=True)
class _Download:
    """A checked document's download URL and the file name it is saved under."""

    download_url: str
    name: Path


def _downloads_to_save(listed: list[_Listed], doctype: str | None) -> list[_Download]:
    """Build and check every kept document before the first download, and return them in order.

    Given ``doctype``, only ``type`` is read from a record before it is kept (see
    ``_keys``); an unreadable ``type`` raises. A record's list position names it when its
    id is absent.

    Raises:
        UnreadableFieldError: A record's ``type`` can't be read, or a kept record holds a
            value a field can't read.
        IncompleteResponseError: As ``_to_download`` raises it, for the first kept document
            that fails.
        UnexpectedResponseError: As ``_to_download`` raises it.
    """
    kept = [
        (entry, _build_document(entry.record))
        for entry in listed
        if doctype is None or read_key(Document, entry.record, "type") == doctype
    ]
    return [_to_download(entry.position, document) for entry, document in kept]


def _to_download(position: int, document: Document) -> _Download:
    """Return ``document``'s download URL and file name, checking the fields they need in order.

    Raises:
        IncompleteResponseError: ``id``, ``type``, ``created_at`` or ``download_url`` is
            absent; its subject is the document's id, or ``documents[<position>]``, its
            place in Robinhood's list, when the id is absent.
        UnexpectedResponseError: ``download_url`` isn't ``https`` on a Robinhood host, or
            ``type`` isn't ASCII letters, digits, ``_`` and ``-`` only, so the file name is
            always one part inside the folder; the error's ``body`` is the document's record,
            and its message doesn't echo the value.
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
    if not _SAFE_TYPE.fullmatch(document.type):
        raise _bad_record(
            document, "a document's type isn't ASCII letters, digits, '_' and '-' only"
        )
    name = Path(all_documents_name(document.created_at.date(), document.type, document.id))
    return _Download(document.download_url, name)


def _bad_record(document: Document, detail: str) -> UnexpectedResponseError:
    """The error for a listed document that can't be saved safely, with its record as ``body``."""
    return UnexpectedResponseError(
        method="GET", url=DOCUMENTS_URL, body=document.raw, detail=detail
    )


def _check_robinhood_url(url: str) -> None:
    if not is_robinhood_link(url):
        # A URL may carry a query, a user name or a password, so the message leaves it out.
        msg = "url must be an https URL on robinhood.com or a subdomain; the value isn't shown"
        raise ValueError(msg)


def _check_dir_path(dir_path: object) -> None:
    if dir_path is not None:
        check_directory("dir_path", dir_path)
