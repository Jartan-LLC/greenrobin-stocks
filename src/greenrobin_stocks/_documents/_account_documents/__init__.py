"""The account documents: the document list and the downloads.

This sub-package holds the ``Document`` model and the document methods of
``SyncMethods`` and ``AsyncMethods``, each guarded and one line over a routine of
``routines.py``. ``files.py`` decides where a file goes and holds the one callable that
writes it. Only ``Document`` is exported from the package.
"""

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
        that names no account, its ``account`` absent, ``null`` or empty, is left out.

        Args:
            account_number: The account or accounts whose documents to keep (a ``str``, or a
                sequence of ``str``); ``None`` keeps the default account's. A document is kept when
                its ``account`` URL names an account asked for; a number spelled in another letter
                case counts when it matches one listed account.

        Returns:
            Every document kept, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: A document returned holds a value a field can't read, or a
                document's ``account`` isn't text; or a listed entry isn't a JSON object, or,
                without ``account_number``, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or a document's ``account`` isn't empty and isn't an account URL
                (``/accounts/<number>/``).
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

        The directory is created if it is missing. A file already at the path is replaced
        whole and keeps its mode: a write that fails, on a full disk or by an interrupt say,
        leaves it as it was. The new file is written beside it and renamed over it, so the
        folder must accept a new file; a symlink stays a link to the new content. Nothing is
        written when the download fails. ``url`` must be ``https`` on ``robinhood.com`` or a
        subdomain, so the session's token goes only to Robinhood.

        Args:
            url: The document's download URL, such as a ``Document``'s ``download_url``.
            file_name: The file's name; ``.pdf`` is added unless it already ends in
                ``.pdf``, in any letter case. It may hold folders below ``dir_path`` but can't
                leave it. ``None`` names the file after the document's id, the path
                segment after ``documents/`` in ``url``.
            dir_path: The directory to save in. ``None`` saves in ``robin_documents`` in
                the current directory.

        Returns:
            The absolute path of the saved file.

        Raises:
            TypeError: An argument of the wrong type.
            ValueError: ``url``, ``file_name`` or ``dir_path`` is empty, ``url`` isn't ``https``
                on ``robinhood.com`` or a subdomain, ``file_name`` is ``None`` and ``url`` has no
                path segment after ``documents/``, ``file_name`` or ``dir_path`` holds a NUL
                character, or the file's name has a root, a drive or a ``..`` part, ends in a
                separator or in ``.pdf`` alone, or has a last part that is empty, ``.`` or
                ``..``.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            OSError: The directory or the file couldn't be written, or the path names a
                directory (``IsADirectoryError``), a FIFO or another file that isn't a regular
                file, which is left as it was.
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

        Each is saved as ``<date>-<type>-<id>.pdf``, where ``<date>`` is the day Robinhood created
        the document (``created_at``), in its own offset. The documents are kept as
        ``get_documents`` keeps them. The directory is created if it is missing, and a file already
        at a path is replaced whole and keeps its mode, as ``download_document`` replaces it. Every
        matching document's ``download_url`` is checked before the first download, so the
        session's token goes only to Robinhood.

        If a download fails part-way, the call raises: the files saved before it stay on
        disk, nothing is written for the failed one, and the later ones aren't requested.

        Args:
            doctype: Save only the documents of this type, such as
                ``"account_statement"``; ``None`` saves every type.
            dir_path: The directory to save in. ``None`` saves in ``robin_documents`` in
                the current directory.
            account_number: The account or accounts whose documents to save (a ``str``, or a
                sequence of ``str``); ``None`` saves the default account's. A document is kept when
                its ``account`` URL names an account asked for; a number spelled in another letter
                case counts when it matches one listed account.

        Returns:
            The absolute paths of the saved files, in the order of the accounts given, each
            account's records in Robinhood's order; ``[]`` when no document matches, in which case
            nothing is created.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``doctype`` or ``dir_path`` is of the wrong type.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``doctype`` or ``dir_path`` is empty, or ``dir_path`` holds a NUL
                character.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            IncompleteResponseError: Before any download, a matching document has no
                ``id``, ``type``, ``created_at`` or ``download_url``.
            UnexpectedResponseError: Before any download, a matching document's ``download_url``
                isn't ``https`` on ``robinhood.com`` or a subdomain, or its ``type`` isn't ASCII
                letters, digits, ``_`` and ``-`` only. A page isn't a page of results, or links
                off Robinhood's hosts; or a document's ``account`` isn't empty and isn't an account
                URL (``/accounts/<number>/``).
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: A matching document holds a value a field can't read, or a
                document's ``account``, or its ``type`` when filtered on, isn't text; nothing is
                downloaded. Or a listed entry isn't a JSON object, or, without ``account_number``,
                has an ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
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
        that names no account, its ``account`` absent, ``null`` or empty, is left out.

        Args:
            account_number: The account or accounts whose documents to keep (a ``str``, or a
                sequence of ``str``); ``None`` keeps the default account's. A document is kept when
                its ``account`` URL names an account asked for; a number spelled in another letter
                case counts when it matches one listed account.

        Returns:
            Every document kept, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: A document returned holds a value a field can't read, or a
                document's ``account`` isn't text; or a listed entry isn't a JSON object, or,
                without ``account_number``, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                or a document's ``account`` isn't empty and isn't an account URL
                (``/accounts/<number>/``).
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

        The directory is created if it is missing. A file already at the path is replaced
        whole and keeps its mode: a write that fails, on a full disk or by an interrupt say,
        leaves it as it was. The new file is written beside it and renamed over it, so the
        folder must accept a new file; a symlink stays a link to the new content. Nothing is
        written when the download fails. ``url`` must be ``https`` on ``robinhood.com`` or a
        subdomain, so the session's token goes only to Robinhood.

        Args:
            url: The document's download URL, such as a ``Document``'s ``download_url``.
            file_name: The file's name; ``.pdf`` is added unless it already ends in
                ``.pdf``, in any letter case. It may hold folders below ``dir_path`` but can't
                leave it. ``None`` names the file after the document's id, the path
                segment after ``documents/`` in ``url``.
            dir_path: The directory to save in. ``None`` saves in ``robin_documents`` in
                the current directory.

        Returns:
            The absolute path of the saved file.

        Raises:
            TypeError: An argument of the wrong type.
            ValueError: ``url``, ``file_name`` or ``dir_path`` is empty, ``url`` isn't ``https``
                on ``robinhood.com`` or a subdomain, ``file_name`` is ``None`` and ``url`` has no
                path segment after ``documents/``, ``file_name`` or ``dir_path`` holds a NUL
                character, or the file's name has a root, a drive or a ``..`` part, ends in a
                separator or in ``.pdf`` alone, or has a last part that is empty, ``.`` or
                ``..``.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            OSError: The directory or the file couldn't be written, or the path names a
                directory (``IsADirectoryError``), a FIFO or another file that isn't a regular
                file, which is left as it was.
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

        Each is saved as ``<date>-<type>-<id>.pdf``, where ``<date>`` is the day Robinhood created
        the document (``created_at``), in its own offset. The documents are kept as
        ``get_documents`` keeps them. The directory is created if it is missing, and a file already
        at a path is replaced whole and keeps its mode, as ``download_document`` replaces it. Every
        matching document's ``download_url`` is checked before the first download, so the
        session's token goes only to Robinhood.

        If a download fails part-way, the call raises: the files saved before it stay on
        disk, nothing is written for the failed one, and the later ones aren't requested.

        Args:
            doctype: Save only the documents of this type, such as
                ``"account_statement"``; ``None`` saves every type.
            dir_path: The directory to save in. ``None`` saves in ``robin_documents`` in
                the current directory.
            account_number: The account or accounts whose documents to save (a ``str``, or a
                sequence of ``str``); ``None`` saves the default account's. A document is kept when
                its ``account`` URL names an account asked for; a number spelled in another letter
                case counts when it matches one listed account.

        Returns:
            The absolute paths of the saved files, in the order of the accounts given, each
            account's records in Robinhood's order; ``[]`` when no document matches, in which case
            nothing is created.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``doctype`` or ``dir_path`` is of the wrong type.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``doctype`` or ``dir_path`` is empty, or ``dir_path`` holds a NUL
                character.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            IncompleteResponseError: Before any download, a matching document has no
                ``id``, ``type``, ``created_at`` or ``download_url``.
            UnexpectedResponseError: Before any download, a matching document's ``download_url``
                isn't ``https`` on ``robinhood.com`` or a subdomain, or its ``type`` isn't ASCII
                letters, digits, ``_`` and ``-`` only. A page isn't a page of results, or links
                off Robinhood's hosts; or a document's ``account`` isn't empty and isn't an account
                URL (``/accounts/<number>/``).
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: A matching document holds a value a field can't read, or a
                document's ``account``, or its ``type`` when filtered on, isn't text; nothing is
                downloaded. Or a listed entry isn't a JSON object, or, without ``account_number``,
                has an ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            OSError: A directory or a file couldn't be written, or a path names a directory
                (``IsADirectoryError``), a FIFO or another file that isn't a regular file, which
                is left as it was.
        """
        return await self._run(
            download_all(
                self._state, doctype=doctype, dir_path=dir_path, account_number=account_number
            )
        )
