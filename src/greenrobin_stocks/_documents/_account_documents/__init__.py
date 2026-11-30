"""The account documents: the document list and the downloads.

This sub-package holds the ``Document`` model and the document methods of
``SyncMethods`` and ``AsyncMethods``, each guarded and one line over a routine of
``routines.py``. ``files.py`` decides where a file goes and holds the one callable that
writes it. Only ``Document`` is exported from the package.
"""

import os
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
    def get_documents(self, *, account_number: str | None = None) -> list[Document]:
        """Read the login's documents, from every page of the list.

        Args:
            account_number: Keep only the documents of this account: those whose
                ``account`` URL ends in it, compared exactly. ``None`` keeps every one.

        Returns:
            Every document, in Robinhood's order; ``[]`` when there is none, or none of
            ``account_number``'s.

        Raises:
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` is empty or holds anything but ASCII letters
                and digits.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: A document returned holds a value a field can't read,
                or, given ``account_number``, a document's ``account`` isn't text.
            UnexpectedResponseError: Given ``account_number``, a document's ``account``
                isn't a URL that can be read.
        """
        return self._run(list_documents(self._state, account_number=account_number))

    @requires_login
    def download_document(
        self,
        url: str,
        *,
        name: str | None = None,
        dirpath: str | os.PathLike[str] | None = None,
    ) -> Path:
        """Download one document and save it as ``<name>.pdf`` in ``dirpath``.

        The directory is created if it is missing, and a file already at the path is
        replaced. Nothing is written when the download fails. ``url`` must be ``https`` on
        ``robinhood.com`` or a subdomain, so the session's token goes only to Robinhood.

        Args:
            url: The document's download URL, such as a ``Document``'s ``download_url``.
            name: The file's name; ``.pdf`` is added unless it already ends in ``.pdf``,
                in any letter case. It may hold folders below ``dirpath`` but can't leave
                it. ``None`` names the file after the document's id, the path segment
                after ``documents/`` in ``url``.
            dirpath: The directory to save in. ``None`` saves in ``robin_documents`` in
                the current directory.

        Returns:
            The absolute path of the saved file.

        Raises:
            TypeError: An argument of the wrong type.
            ValueError: ``url``, ``name`` or ``dirpath`` is empty, ``url`` isn't ``https``
                on ``robinhood.com`` or a subdomain, ``name`` is ``None`` and ``url`` has no
                path segment after ``documents/``, or the file's name has a root, a drive
                or a ``..`` part, or ends in a separator or in ``.pdf`` alone.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            OSError: The directory or the file couldn't be written.
        """
        return self._run(download_one(self._state, url, name=name, dirpath=dirpath))

    @requires_login
    def download_all_documents(
        self,
        *,
        doctype: str | None = None,
        dirpath: str | os.PathLike[str] | None = None,
        account_number: str | None = None,
    ) -> list[Path]:
        """Download the login's documents and save each as ``<date>-<type>-<id>.pdf``.

        ``<date>`` is the day Robinhood created the document (``created_at``), in its own
        offset. The directory is created if it is missing, and a file already at a path is
        replaced. Every matching document's ``download_url`` is checked before the first
        download, so the session's token goes only to Robinhood.

        If a download fails part-way, the call raises: the files saved before it stay on
        disk, nothing is written for the failed one, and the later ones aren't requested.

        Args:
            doctype: Save only the documents of this type, such as
                ``"account_statement"``; ``None`` saves every type.
            dirpath: The directory to save in. ``None`` saves in ``robin_documents`` in
                the current directory.
            account_number: Save only this account's documents, matched as
                ``get_documents`` matches them; ``None`` saves every account's.

        Returns:
            The absolute paths of the saved files, in list order; ``[]`` when no document
            matches, in which case nothing is created.

        Raises:
            TypeError: An argument of the wrong type.
            ValueError: ``doctype`` or ``dirpath`` is empty, or ``account_number`` is
                empty or holds anything but ASCII letters and digits.
            IncompleteResponseError: Before any download, a matching document has no
                ``id``, ``type``, ``created_at`` or ``download_url``.
            UnexpectedResponseError: Before any download, a matching document's
                ``download_url`` isn't ``https`` on ``robinhood.com`` or a subdomain, or its
                ``type`` gives a file name outside ``dirpath``; or, given ``account_number``,
                a document's ``account`` isn't a URL that can be read.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: A matching document holds a value a field can't read,
                or a document's ``account`` or ``type``, when filtered on, isn't text;
                nothing is downloaded.
            OSError: A directory or a file couldn't be written.
        """
        return self._run(
            download_all(
                self._state, doctype=doctype, dirpath=dirpath, account_number=account_number
            )
        )


class AsyncMethods(AsyncCore):
    """The document list and downloads on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_documents(self, *, account_number: str | None = None) -> list[Document]:
        """Read the login's documents, from every page of the list.

        Args:
            account_number: Keep only the documents of this account: those whose
                ``account`` URL ends in it, compared exactly. ``None`` keeps every one.

        Returns:
            Every document, in Robinhood's order; ``[]`` when there is none, or none of
            ``account_number``'s.

        Raises:
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` is empty or holds anything but ASCII letters
                and digits.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: A document returned holds a value a field can't read,
                or, given ``account_number``, a document's ``account`` isn't text.
            UnexpectedResponseError: Given ``account_number``, a document's ``account``
                isn't a URL that can be read.
        """
        return await self._run(list_documents(self._state, account_number=account_number))

    @requires_login
    async def download_document(
        self,
        url: str,
        *,
        name: str | None = None,
        dirpath: str | os.PathLike[str] | None = None,
    ) -> Path:
        """Download one document and save it as ``<name>.pdf`` in ``dirpath``.

        The directory is created if it is missing, and a file already at the path is
        replaced. Nothing is written when the download fails. ``url`` must be ``https`` on
        ``robinhood.com`` or a subdomain, so the session's token goes only to Robinhood.

        Args:
            url: The document's download URL, such as a ``Document``'s ``download_url``.
            name: The file's name; ``.pdf`` is added unless it already ends in ``.pdf``,
                in any letter case. It may hold folders below ``dirpath`` but can't leave
                it. ``None`` names the file after the document's id, the path segment
                after ``documents/`` in ``url``.
            dirpath: The directory to save in. ``None`` saves in ``robin_documents`` in
                the current directory.

        Returns:
            The absolute path of the saved file.

        Raises:
            TypeError: An argument of the wrong type.
            ValueError: ``url``, ``name`` or ``dirpath`` is empty, ``url`` isn't ``https``
                on ``robinhood.com`` or a subdomain, ``name`` is ``None`` and ``url`` has no
                path segment after ``documents/``, or the file's name has a root, a drive
                or a ``..`` part, or ends in a separator or in ``.pdf`` alone.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            OSError: The directory or the file couldn't be written.
        """
        return await self._run(download_one(self._state, url, name=name, dirpath=dirpath))

    @requires_login
    async def download_all_documents(
        self,
        *,
        doctype: str | None = None,
        dirpath: str | os.PathLike[str] | None = None,
        account_number: str | None = None,
    ) -> list[Path]:
        """Download the login's documents and save each as ``<date>-<type>-<id>.pdf``.

        ``<date>`` is the day Robinhood created the document (``created_at``), in its own
        offset. The directory is created if it is missing, and a file already at a path is
        replaced. Every matching document's ``download_url`` is checked before the first
        download, so the session's token goes only to Robinhood.

        If a download fails part-way, the call raises: the files saved before it stay on
        disk, nothing is written for the failed one, and the later ones aren't requested.

        Args:
            doctype: Save only the documents of this type, such as
                ``"account_statement"``; ``None`` saves every type.
            dirpath: The directory to save in. ``None`` saves in ``robin_documents`` in
                the current directory.
            account_number: Save only this account's documents, matched as
                ``get_documents`` matches them; ``None`` saves every account's.

        Returns:
            The absolute paths of the saved files, in list order; ``[]`` when no document
            matches, in which case nothing is created.

        Raises:
            TypeError: An argument of the wrong type.
            ValueError: ``doctype`` or ``dirpath`` is empty, or ``account_number`` is
                empty or holds anything but ASCII letters and digits.
            IncompleteResponseError: Before any download, a matching document has no
                ``id``, ``type``, ``created_at`` or ``download_url``.
            UnexpectedResponseError: Before any download, a matching document's
                ``download_url`` isn't ``https`` on ``robinhood.com`` or a subdomain, or its
                ``type`` gives a file name outside ``dirpath``; or, given ``account_number``,
                a document's ``account`` isn't a URL that can be read.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: A matching document holds a value a field can't read,
                or a document's ``account`` or ``type``, when filtered on, isn't text;
                nothing is downloaded.
            OSError: A directory or a file couldn't be written.
        """
        return await self._run(
            download_all(
                self._state, doctype=doctype, dirpath=dirpath, account_number=account_number
            )
        )
