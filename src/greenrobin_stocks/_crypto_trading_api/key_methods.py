"""The key methods on both clients: give, save and load the official API's keys.

None needs a login: the official Crypto Trading API signs each request with the keys
instead of the app session.
"""

import os

from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._crypto_trading_api.keyfile import load_keys, save_keys
from greenrobin_stocks._crypto_trading_api.keys import set_keys


class SyncMethods(SyncCore):
    """The official Crypto Trading API methods on ``Client``."""

    def set_crypto_api_keys(self, api_key: str, private_key: str) -> None:
        """Give the client the keys Robinhood's official Crypto Trading API signs with.

        The client holds them, replacing any it held, until it is given others; no other
        client sees them. Nothing is sent: a key Robinhood doesn't know is refused only
        when a request uses it. No log, exception or ``repr`` holds a key.

        Args:
            api_key: The API key Robinhood shows when you create the credential, such as
                ``"rh-api-..."``.
            private_key: The Ed25519 private key you registered the credential's public
                key for, as the standard base64 text of its 32-byte seed.

        Raises:
            TypeError: ``api_key`` or ``private_key`` isn't a ``str``; the keys held are
                kept.
            ValueError: ``api_key`` is empty or holds a character outside visible ASCII,
                or ``private_key`` isn't the standard base64 of a 32-byte Ed25519 private
                key; the keys held are kept.
        """
        set_keys(self._state, api_key, private_key)

    def save_crypto_api_keys(self, *, path: str | os.PathLike[str] | None = None) -> None:
        """Save the keys the client holds to a private key file, replacing it whole.

        By default the file sits beside the session file, in the directory
        ``session_dir`` names (``~/.tokens`` by default), named
        ``robinhood<session_name>.crypto-api-keys.json``. The file holds both keys, so
        keep it as private as the session file: never commit it or share it. After every
        write it is ``0600``, a directory the library creates for it is ``0700``, and a
        directory that already existed keeps its mode. On Windows the file sits in your
        user profile and these POSIX modes aren't applied. A write that fails leaves the
        old file whole.

        Args:
            path: The file to write instead. A leading ``~`` or ``~user`` names that home
                directory; a path still relative is taken from the working directory.

        Raises:
            TypeError: ``path`` isn't a ``str``, an ``os.PathLike`` giving a ``str``, or
                ``None``; nothing is written.
            RuntimeError: ``path`` starts with a ``~`` or ``~user`` that can't be expanded
                (no home directory, or on POSIX an unknown user); nothing is written.
            CryptoApiKeysMissingError: The client holds no keys; nothing is written.
            OSError: The file couldn't be written.
        """
        self._run(save_keys(self._state, path=path))

    def load_crypto_api_keys(self, *, path: str | os.PathLike[str] | None = None) -> None:
        """Load the keys from a key file ``save_crypto_api_keys`` wrote on either client.

        The client then holds the file's keys, replacing any it held; a load that raises
        keeps the keys held before. By default the file is the one
        ``save_crypto_api_keys`` writes, beside the session file. On Windows the
        file sits in your user profile, and the library writes it without POSIX modes. Where
        the platform has POSIX modes, a file group or others can read, or one you don't own,
        logs a WARNING naming it and advising ``chmod 600``, and still loads: keep it
        ``0600``, as ``save_crypto_api_keys`` leaves it.

        Args:
            path: The file to read instead. A leading ``~`` or ``~user`` names that home
                directory; a path still relative is taken from the working directory.

        Raises:
            TypeError: ``path`` isn't a ``str``, an ``os.PathLike`` giving a ``str``, or
                ``None``.
            RuntimeError: ``path`` starts with a ``~`` or ``~user`` that can't be expanded
                (no home directory, or on POSIX an unknown user); nothing is read.
            FileNotFoundError: No file is at the path.
            ValueError: The file isn't a key file this library wrote, or holds a key that
                can't be used; the message names the file and the key, never its value.
            OSError: The file couldn't be read.
        """
        self._run(load_keys(self._state, path=path))


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API methods on ``AsyncClient``, as coroutines."""

    async def set_crypto_api_keys(self, api_key: str, private_key: str) -> None:
        """Give the client the keys Robinhood's official Crypto Trading API signs with.

        The client holds them, replacing any it held, until it is given others; no other
        client sees them. Nothing is sent: a key Robinhood doesn't know is refused only
        when a request uses it. No log, exception or ``repr`` holds a key.

        Args:
            api_key: The API key Robinhood shows when you create the credential, such as
                ``"rh-api-..."``.
            private_key: The Ed25519 private key you registered the credential's public
                key for, as the standard base64 text of its 32-byte seed.

        Raises:
            TypeError: ``api_key`` or ``private_key`` isn't a ``str``; the keys held are
                kept.
            ValueError: ``api_key`` is empty or holds a character outside visible ASCII,
                or ``private_key`` isn't the standard base64 of a 32-byte Ed25519 private
                key; the keys held are kept.
        """
        set_keys(self._state, api_key, private_key)

    async def save_crypto_api_keys(self, *, path: str | os.PathLike[str] | None = None) -> None:
        """Save the keys the client holds to a private key file, replacing it whole.

        By default the file sits beside the session file, in the directory
        ``session_dir`` names (``~/.tokens`` by default), named
        ``robinhood<session_name>.crypto-api-keys.json``. The file holds both keys, so
        keep it as private as the session file: never commit it or share it. After every
        write it is ``0600``, a directory the library creates for it is ``0700``, and a
        directory that already existed keeps its mode. On Windows the file sits in your
        user profile and these POSIX modes aren't applied. A write that fails leaves the
        old file whole.

        Args:
            path: The file to write instead. A leading ``~`` or ``~user`` names that home
                directory; a path still relative is taken from the working directory.

        Raises:
            TypeError: ``path`` isn't a ``str``, an ``os.PathLike`` giving a ``str``, or
                ``None``; nothing is written.
            RuntimeError: ``path`` starts with a ``~`` or ``~user`` that can't be expanded
                (no home directory, or on POSIX an unknown user); nothing is written.
            CryptoApiKeysMissingError: The client holds no keys; nothing is written.
            OSError: The file couldn't be written.
        """
        await self._run(save_keys(self._state, path=path))

    async def load_crypto_api_keys(self, *, path: str | os.PathLike[str] | None = None) -> None:
        """Load the keys from a key file ``save_crypto_api_keys`` wrote on either client.

        The client then holds the file's keys, replacing any it held; a load that raises
        keeps the keys held before. By default the file is the one
        ``save_crypto_api_keys`` writes, beside the session file. On Windows the
        file sits in your user profile, and the library writes it without POSIX modes. Where
        the platform has POSIX modes, a file group or others can read, or one you don't own,
        logs a WARNING naming it and advising ``chmod 600``, and still loads: keep it
        ``0600``, as ``save_crypto_api_keys`` leaves it.

        Args:
            path: The file to read instead. A leading ``~`` or ``~user`` names that home
                directory; a path still relative is taken from the working directory.

        Raises:
            TypeError: ``path`` isn't a ``str``, an ``os.PathLike`` giving a ``str``, or
                ``None``.
            RuntimeError: ``path`` starts with a ``~`` or ``~user`` that can't be expanded
                (no home directory, or on POSIX an unknown user); nothing is read.
            FileNotFoundError: No file is at the path.
            ValueError: The file isn't a key file this library wrote, or holds a key that
                can't be used; the message names the file and the key, never its value.
            OSError: The file couldn't be read.
        """
        await self._run(load_keys(self._state, path=path))
