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

from greenrobin_stocks._core.files import replace_whole
from greenrobin_stocks._inputs.path_input import check_file_end, check_inside, existing_file_mode

DEFAULT_DIRECTORY = "robin_documents"


def directory_or_default(dir_path: str | os.PathLike[str] | None) -> Path:
    """Return the directory to save in: ``dir_path``, or ``robin_documents`` when it is ``None``.

    A trailing separator names the same directory; nothing is read from the disk.
    """
    return Path(DEFAULT_DIRECTORY if dir_path is None else dir_path)


def pdf_file(parameter: str, name: str) -> Path:
    """Return the path, below the directory, that ``name`` saves its PDF at.

    ``name`` is kept as given when it ends in ``.pdf`` in any case, and gains ``.pdf``
    otherwise. The message names ``parameter`` and doesn't echo the name.

    Raises:
        ValueError: ``name`` holds a NUL character, ends in a separator or in ``.pdf`` alone,
            either of which would save a hidden file named ``.pdf``, or its last part is
            empty, ``.`` or ``..`` (``check_file_end``); or it has a root, a drive or a ``..``
            part (``check_inside``).
    """
    check_file_end(parameter, name, ".pdf")
    path = Path(name if name[-4:].lower() == ".pdf" else f"{name}.pdf")
    check_inside(parameter, path)
    return path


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
    msg = "url has no path segment after 'documents/' to name the file from; pass file_name="
    raise ValueError(msg)


def all_documents_name(created: datetime.date, doctype: str, document_id: str) -> str:
    """Return the file name ``download_all_documents`` gives a document."""
    return f"{created.isoformat()}-{doctype}-{document_id}.pdf"


def saver(path: Path, content: bytes) -> Callable[[], Path]:
    """Return a callable that saves ``content`` at ``path`` and returns the absolute path.

    The callable creates the missing directories, then writes as the export's ``csv_saver``
    does: it probes ``path`` (``existing_file_mode``), so a directory there raises
    ``IsADirectoryError`` and another file that isn't a regular file an ``OSError``, without
    blocking and with nothing written, then replaces the file whole through ``replace_whole``.
    A failed write leaves the previous file as it was, or no file; a file already at ``path``
    keeps its permission bits; a symlink stays a link to the new content. It reads the working
    directory for the absolute path. An ``OSError`` propagates.
    """

    def save() -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = existing_file_mode(path)
        replace_whole(Path(os.path.realpath(path)), content, mode)
        return path.absolute()

    return save
