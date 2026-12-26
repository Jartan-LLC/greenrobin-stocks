"""The key file: where it is, what it holds, and the routines that save and load it.

The file is a UTF-8 JSON object holding a format marker, a version and both key texts, so a
client of either kind, or a later release, can tell a file this library wrote. It is
written through ``write_private``, as the session file is: replaced whole, ``0600``, a
directory the library creates ``0700``. It is read through ``read_private``, which logs a
WARNING for a file that isn't private to the user, as the session file's load does.
"""

import functools
import json
import os
from pathlib import Path
from typing import cast

from greenrobin_stocks._core import (
    ClientState,
    Routine,
    blocking,
    read_private,
    write_private,
)
from greenrobin_stocks._crypto_trading_api.errors import CryptoApiKeysMissingError
from greenrobin_stocks._crypto_trading_api.keys import (
    CryptoApiKeys,
    CryptoTradingApiState,
    KeyFault,
    check_keys,
)
from greenrobin_stocks._sessions.settings import SESSION_FILE_SUFFIX
from greenrobin_stocks._sessions.state import SessionState

KEY_FILE_FORMAT = "greenrobin_stocks.crypto_api_keys"
KEY_FILE_VERSION = 1

_KEY_FILE_SUFFIX = ".crypto-api-keys.json"


def key_file_path(state: ClientState, path: object) -> Path:
    """Return the key file's path: ``path`` as given, or the default beside the session file.

    The default sits in the session file's directory, under the session file's name with
    ``.session.json`` replaced by ``.crypto-api-keys.json``, so it carries ``session_name``.
    A leading ``~`` or ``~user`` in ``path`` is expanded to that home directory; a ``path``
    still relative is taken from the working directory.

    Args:
        state: The client's state.
        path: A ``str``, an ``os.PathLike`` giving a ``str``, or ``None`` for the default.

    Returns:
        The key file's path.

    Raises:
        TypeError: ``path`` is of another type.
        RuntimeError: ``path`` starts with a ``~`` or ``~user`` that can't be expanded (no
            home directory, or on POSIX an unknown user).
    """
    if path is None:
        session_file = state.get(SessionState).settings.session_file
        name = session_file.name.removesuffix(SESSION_FILE_SUFFIX) + _KEY_FILE_SUFFIX
        return session_file.with_name(name)
    value = os.fspath(cast("os.PathLike[str]", path)) if isinstance(path, os.PathLike) else path
    if not isinstance(value, str):
        msg = (
            f"path must be a str, an os.PathLike giving a str, or None, not {type(value).__name__}"
        )
        raise TypeError(msg)
    return Path(value).expanduser()


def save_keys(state: ClientState, *, path: object) -> Routine[None]:
    """Write the keys the client holds to the key file, replacing it whole.

    Args:
        state: The client's state.
        path: The key file, as ``key_file_path`` takes it.

    Raises:
        TypeError: As ``key_file_path`` raises it; nothing is written.
        RuntimeError: As ``key_file_path`` raises it; nothing is written.
        CryptoApiKeysMissingError: The client holds no keys; nothing is written.
        OSError: The file couldn't be written; the old file, if any, is kept whole.
    """
    target = key_file_path(state, path)
    keys = state.get(CryptoTradingApiState).keys
    if keys is None:
        raise CryptoApiKeysMissingError
    content = {
        "format": KEY_FILE_FORMAT,
        "version": KEY_FILE_VERSION,
        "api_key": keys.api_key,
        "private_key": keys.private_key,
    }
    data = json.dumps(content).encode("utf-8")
    yield from blocking(functools.partial(write_private, target, data))


def load_keys(state: ClientState, *, path: object) -> Routine[None]:
    """Read the key file and make its keys the client's, replacing any it held.

    Where the platform has POSIX modes, a file group or others can read, or one the effective
    user doesn't own, logs a WARNING naming the file and advising ``chmod 600``, and still
    loads; the file's mode is left as it is.

    Args:
        state: The client's state.
        path: The key file, as ``key_file_path`` takes it.

    Raises:
        TypeError: As ``key_file_path`` raises it.
        RuntimeError: As ``key_file_path`` raises it; nothing is read, the keys held are kept.
        FileNotFoundError: No file is at the path; the keys held are kept.
        ValueError: The file isn't one this library wrote, or holds a key that can't be
            used; the keys held are kept.
        OSError: The file couldn't be read, such as for its permissions; the keys held are
            kept.
    """
    source = key_file_path(state, path)
    data = yield from blocking(functools.partial(read_private, source))
    state.get(CryptoTradingApiState).keys = _read(source, data)


def _read(source: Path, data: bytes) -> CryptoApiKeys:
    texts = _key_texts(data)
    if texts is None:
        msg = f"{source} is not a Crypto Trading API key file this library wrote"
        raise ValueError(msg)
    result = check_keys(*texts)
    if isinstance(result, KeyFault):
        msg = f"{source} holds an unusable {result.name}: it must be {result.reason}"
        raise ValueError(msg)
    return result


def _key_texts(data: bytes) -> tuple[str, str] | None:
    """The file's two key texts, or ``None`` for a file this library didn't write."""
    try:
        content: object = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        # UnicodeDecodeError, json.JSONDecodeError (which holds the text), or JSON nested
        # too deep for the decoder.
        return None
    if not isinstance(content, dict):
        return None
    fields = cast("dict[str, object]", content)
    version = fields.get("version")
    api_key, private_key = fields.get("api_key"), fields.get("private_key")
    if (
        fields.get("format") != KEY_FILE_FORMAT
        # 1.0 and true equal 1 in Python; the file's version is the integer.
        or type(version) is not int
        or version != KEY_FILE_VERSION
        or not isinstance(api_key, str)
        or not isinstance(private_key, str)
    ):
        return None
    return api_key, private_key
