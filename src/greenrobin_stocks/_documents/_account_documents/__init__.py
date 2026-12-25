"""The account documents: the document list and the downloads."""

import os
from collections.abc import Sequence
from pathlib import Path

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._documents._account_documents.models import Document
from greenrobin_stocks._documents._account_documents.routines import (
    download_all,
    download_one,
    list_documents,
)

__all__: list[str] = ["Document"]


class SyncMethods(SyncCore):
    """The document list and downloads on ``Client``."""

    @requires_login
    def get_documents(self, *, account_number: str | Sequence[str] | None = None) -> list[Document]:
        """Read the default account's documents, or those of the account or accounts given.

        The account listing is read first, then every page of the document list, once: Robinhood
        lists every account's documents together, and the call keeps the asked accounts'. A document
        whose ``account`` is absent, ``null`` or empty is left out.

        Args:
            account_number: The account or accounts whose documents to keep; ``None`` keeps the
                default account's.

        Returns:
            Every document kept, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the account
                listing or a document.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or a document's ``account`` isn't empty and isn't an account URL.
        """
        return self._run(list_documents(self._state, account_number=account_number))

    @requires_login
    def download_document(
        self,
        url: str,
        *,
        file_name: str | None = None,
        dir_path: str | os.PathLike[str] | None = None,
    ) -> Path:
        """Download one document and save it as ``<file_name>.pdf`` in ``dir_path``.

        The directory is created if it is missing. A file already at the path is replaced whole and
        keeps its mode; a write that fails, on a full disk or by an interrupt say, leaves it as it
        was, and nothing is written when the download fails. The new file is written beside it and
        renamed over it, so the folder must accept a new file; a symlink stays a link to the new
        content. ``url`` must be ``https`` on ``robinhood.com`` or a subdomain, so the session's
        token goes only to Robinhood.

        Args:
            url: The document's download URL, such as a ``Document``'s ``download_url``.
            file_name: The file's name; ``.pdf`` is added unless it already ends in
                ``.pdf``, in any letter case. It may hold folders below ``dir_path`` but can't
                leave it. ``None`` names the file after the document's id, the path
                segment after ``documents/`` in ``url``.
            dir_path: The directory to save in; ``None`` saves in ``robin_documents`` in the current
                directory.

        Returns:
            The absolute path of the saved file.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type.
            ValueError: An argument's value is invalid, such as an empty one, a ``url`` that isn't
                ``https`` on ``robinhood.com`` or a subdomain, or a ``file_name`` with a ``..`` part
                or ending in ``.pdf`` alone; or ``file_name`` is ``None`` and ``url`` has no path
                segment after ``documents/``.
            RequestFailedError: A request failed.
            OSError: A directory or a file couldn't be written, or a path names a directory
                (``IsADirectoryError``), a FIFO or another file that isn't a regular file, which is
                left as it was.
        """
        return self._run(download_one(self._state, url, file_name=file_name, dir_path=dir_path))

    @requires_login
    def download_all_documents(
        self,
        *,
        doctype: str | None = None,
        dir_path: str | os.PathLike[str] | None = None,
        account_number: str | Sequence[str] | None = None,
    ) -> list[Path]:
        """Download the default account's documents, or those of the account or accounts given.

        Each is saved in ``dir_path`` as ``<date>-<type>-<id>.pdf``, where ``<date>`` is the day
        Robinhood created the document (``created_at``), in its own offset. The documents are read
        and kept as ``get_documents`` reads and keeps them. Every kept document is checked before
        the first download, so a missing or refused field stops the call before any download, and
        the session's token goes only to Robinhood. The directory is created if it is missing, and a
        file already at a path is replaced as ``download_document`` replaces it.

        If a download fails part-way, the call raises: the files saved before it stay on
        disk, nothing is written for the failed one, and the later ones aren't requested.

        Args:
            doctype: Save only the documents of this type, such as
                ``"account_statement"``; ``None`` saves every type.
            dir_path: The directory to save in; ``None`` saves in ``robin_documents`` in the current
                directory.
            account_number: The account or accounts whose documents to save; ``None`` saves the
                default account's.

        Returns:
            The absolute paths of the saved files, in the order of the accounts given, each
            account's records in Robinhood's order; ``[]`` when no document matches, with nothing
            created.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty ``doctype``, an empty
                sequence or an account number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            IncompleteResponseError: Before any download, a kept document has no ``id``, ``type``,
                ``created_at`` or ``download_url``.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or a document's ``account`` isn't empty and isn't an account URL; or, before any
                download, a kept document's ``download_url`` isn't ``https`` on ``robinhood.com`` or
                a subdomain, or its ``type`` isn't ASCII letters, digits, ``_`` and ``-`` only.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the account
                listing or a document; nothing is downloaded.
            OSError: A directory or a file couldn't be written, or a path names a directory
                (``IsADirectoryError``), a FIFO or another file that isn't a regular file, which
                is left as it was.
        """
        return self._run(
            download_all(
                self._state, doctype=doctype, dir_path=dir_path, account_number=account_number
            )
        )


class AsyncMethods(AsyncCore):
    """The document list and downloads on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_documents(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[Document]:
        """Read the default account's documents, or those of the account or accounts given.

        The account listing is read first, then every page of the document list, once: Robinhood
        lists every account's documents together, and the call keeps the asked accounts'. A document
        whose ``account`` is absent, ``null`` or empty is left out.

        Args:
            account_number: The account or accounts whose documents to keep; ``None`` keeps the
                default account's.

        Returns:
            Every document kept, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the account
                listing or a document.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or a document's ``account`` isn't empty and isn't an account URL.
        """
        return await self._run(list_documents(self._state, account_number=account_number))

    @requires_login
    async def download_document(
        self,
        url: str,
        *,
        file_name: str | None = None,
        dir_path: str | os.PathLike[str] | None = None,
    ) -> Path:
        """Download one document and save it as ``<file_name>.pdf`` in ``dir_path``.

        The directory is created if it is missing. A file already at the path is replaced whole and
        keeps its mode; a write that fails, on a full disk or by an interrupt say, leaves it as it
        was, and nothing is written when the download fails. The new file is written beside it and
        renamed over it, so the folder must accept a new file; a symlink stays a link to the new
        content. ``url`` must be ``https`` on ``robinhood.com`` or a subdomain, so the session's
        token goes only to Robinhood.

        Args:
            url: The document's download URL, such as a ``Document``'s ``download_url``.
            file_name: The file's name; ``.pdf`` is added unless it already ends in
                ``.pdf``, in any letter case. It may hold folders below ``dir_path`` but can't
                leave it. ``None`` names the file after the document's id, the path
                segment after ``documents/`` in ``url``.
            dir_path: The directory to save in; ``None`` saves in ``robin_documents`` in the current
                directory.

        Returns:
            The absolute path of the saved file.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type.
            ValueError: An argument's value is invalid, such as an empty one, a ``url`` that isn't
                ``https`` on ``robinhood.com`` or a subdomain, or a ``file_name`` with a ``..`` part
                or ending in ``.pdf`` alone; or ``file_name`` is ``None`` and ``url`` has no path
                segment after ``documents/``.
            RequestFailedError: A request failed.
            OSError: A directory or a file couldn't be written, or a path names a directory
                (``IsADirectoryError``), a FIFO or another file that isn't a regular file, which is
                left as it was.
        """
        return await self._run(
            download_one(self._state, url, file_name=file_name, dir_path=dir_path)
        )

    @requires_login
    async def download_all_documents(
        self,
        *,
        doctype: str | None = None,
        dir_path: str | os.PathLike[str] | None = None,
        account_number: str | Sequence[str] | None = None,
    ) -> list[Path]:
        """Download the default account's documents, or those of the account or accounts given.

        Each is saved in ``dir_path`` as ``<date>-<type>-<id>.pdf``, where ``<date>`` is the day
        Robinhood created the document (``created_at``), in its own offset. The documents are read
        and kept as ``get_documents`` reads and keeps them. Every kept document is checked before
        the first download, so a missing or refused field stops the call before any download, and
        the session's token goes only to Robinhood. The directory is created if it is missing, and a
        file already at a path is replaced as ``download_document`` replaces it.

        If a download fails part-way, the call raises: the files saved before it stay on
        disk, nothing is written for the failed one, and the later ones aren't requested.

        Args:
            doctype: Save only the documents of this type, such as
                ``"account_statement"``; ``None`` saves every type.
            dir_path: The directory to save in; ``None`` saves in ``robin_documents`` in the current
                directory.
            account_number: The account or accounts whose documents to save; ``None`` saves the
                default account's.

        Returns:
            The absolute paths of the saved files, in the order of the accounts given, each
            account's records in Robinhood's order; ``[]`` when no document matches, with nothing
            created.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``.
            ValueError: An argument's value is invalid, such as an empty ``doctype``, an empty
                sequence or an account number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            IncompleteResponseError: Before any download, a kept document has no ``id``, ``type``,
                ``created_at`` or ``download_url``.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or a document's ``account`` isn't empty and isn't an account URL; or, before any
                download, a kept document's ``download_url`` isn't ``https`` on ``robinhood.com`` or
                a subdomain, or its ``type`` isn't ASCII letters, digits, ``_`` and ``-`` only.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the account
                listing or a document; nothing is downloaded.
            OSError: A directory or a file couldn't be written, or a path names a directory
                (``IsADirectoryError``), a FIFO or another file that isn't a regular file, which
                is left as it was.
        """
        return await self._run(
            download_all(
                self._state, doctype=doctype, dir_path=dir_path, account_number=account_number
            )
        )
