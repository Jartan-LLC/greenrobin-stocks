"""The session store: reading and writing the session file, the only code that touches it.

``load`` and ``save`` are routines that do their file work through the blocking effect. Each
takes the ``HeldFile`` that ``locking.locked`` returns, so neither runs without the file's
locks; the caller releases them in ``finally``. The file's format is ``codec``'s, whose
``encode`` and ``decode`` are importable from here too. ``save_failure`` is the one shape of a
save that fails without raising: a login and a renewal each go on, and log their own WARNING.
"""

import contextlib
import functools
import logging
import re
from pathlib import Path

from greenrobin_stocks._core import Routine, blocking, read_private, write_private
from greenrobin_stocks._sessions.codec import (
    decode as decode,  # noqa: PLC0414 -- re-exported, the store path kept
)
from greenrobin_stocks._sessions.codec import (
    encode as encode,  # noqa: PLC0414 -- re-exported, the store path kept
)
from greenrobin_stocks._sessions.locking import HeldFile
from greenrobin_stocks._sessions.record import SessionRecord

_logger = logging.getLogger(__name__)


def _read(path: Path, *, quiet: bool) -> bytes | None:
    try:
        return read_private(path, quiet=quiet)
    except FileNotFoundError:
        return None


def load(held: HeldFile, *, quiet: bool = False) -> Routine[SessionRecord | None]:
    """Read the session file whose locks ``held`` holds.

    Args:
        held: The session file's locks, from ``locked``.
        quiet: Whether to leave the file unlogged, for a read before a save that replaces it:
            neither ``read_private``'s WARNING nor the INFO record below.

    Returns:
        Its record; ``None`` when it is absent, or unusable, which one INFO record says,
        naming the file and none of its content, unless ``quiet``.
    """
    path = held.path
    data = yield from blocking(functools.partial(_read, path, quiet=quiet))
    if data is None:
        return None
    record = decode(data)
    if record is None and not quiet:
        _logger.info("The stored session in %s can't be used", path)
    return record


def save(held: HeldFile, record: SessionRecord) -> Routine[None]:
    """Write ``record`` with ``write_private`` to the session file whose locks ``held`` holds.

    It first removes the new files earlier saves left beside the session file, killed between
    creating one and the replace: each holds a session's tokens, and under the locks none is
    a save under way. ``write_private`` doesn't do this, since its other callers may hold no
    lock. A directory it can't list, or a file it can't remove, leaves the files, and the save
    goes on.

    Args:
        held: The session file's locks, from ``locked``.
        record: The session to store.
    """
    path = held.path
    yield from blocking(functools.partial(_remove_left_over, path))
    yield from blocking(functools.partial(write_private, path, encode(record)))


def save_failure(saving: Routine[None]) -> Routine[str | None]:
    """Run a routine that saves the session file; return why it failed, for a WARNING.

    Args:
        saving: The routine: a ``save``, or the steps around one that take its locks.

    Returns:
        ``None`` when it ran to its end; when an ``OSError`` stopped it, the reason
        ``failure_reason`` gives.
    """
    try:
        yield from saving
    except OSError as error:
        return failure_reason(error)
    return None


def _remove_left_over(path: Path) -> None:
    # ``write_private``'s ``mkstemp`` puts eight random lower-case letters, digits or
    # underscores between the prefix and suffix it is given, so only its files match.
    left_over = re.compile(rf"\.{re.escape(path.name)}\.[a-z0-9_]{{8}}\.tmp")
    try:
        entries = list(path.parent.iterdir())
    except OSError:
        # The directory may not exist yet; ``write_private`` makes it, or raises.
        return
    for entry in entries:
        if left_over.fullmatch(entry.name):
            with contextlib.suppress(OSError):
                entry.unlink(missing_ok=True)


def failure_reason(error: OSError) -> str:
    """Say why a file operation of the store failed, for a log record.

    Only the operating system's text is used: an ``OSError`` raised with a message of its
    raiser's could hold anything, a token included.

    Args:
        error: The failure.

    Returns:
        ``error.strerror``, or the exception's class name when it has none.
    """
    return error.strerror or type(error).__name__
