"""Where a downloaded document is saved, and the one callable that saves it.

Every function here is pure except the callable ``saver`` returns, which is the only code
of the documents that touches the disk. Each routine passes it to ``blocking`` once per
file, after that file's bytes have arrived, so a failed download writes nothing and the
writes run off ``AsyncClient``'s event loop.
"""

import datetime
import os
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_DIRECTORY = "robin_documents"


def directory(dirpath: str | os.PathLike[str] | None) -> Path:
    """Return the directory to save in: ``dirpath``, or ``robin_documents`` when it is ``None``.

    A trailing separator names the same directory; nothing is read from the disk.
    """
    return Path(DEFAULT_DIRECTORY if dirpath is None else dirpath)


def pdf_name(name: str) -> str:
    """Return ``name`` as a PDF file name: as given when it ends in ``.pdf`` in any case."""
    return name if name[-4:].lower() == ".pdf" else f"{name}.pdf"


def name_from_url(url: str) -> str:
    """Return the first non-empty path segment after the URL's first ``documents`` segment.

    Raises:
        ValueError: The URL's path has no such segment. The message doesn't echo the URL.
    """
    segments = urlsplit(url).path.split("/")
    if "documents" in segments:
        following = segments[segments.index("documents") + 1 :]
        named = next((segment for segment in following if segment), None)
        if named is not None:
            return named
    msg = "url has no path segment after 'documents/' to name the file from; pass name="
    raise ValueError(msg)


def all_documents_name(created: datetime.date, doctype: str, document_id: str) -> str:
    """Return the file name ``download_all_documents`` gives a document."""
    return f"{created.isoformat()}-{doctype}-{document_id}.pdf"


def saver(path: Path, content: bytes) -> Callable[[], Path]:
    """Return a callable that saves ``content`` at ``path`` and returns the absolute path.

    The callable creates the missing directories, replaces a file already at ``path``, and
    reads the working directory for the absolute path. An ``OSError`` propagates.
    """

    def save() -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path.absolute()

    return save
