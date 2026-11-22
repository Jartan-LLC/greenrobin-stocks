"""The keys a client holds, the checks a key passes, and the per-client holder.

A client holds at most one ``CryptoApiKeys``, in its ``CryptoTradingApiState``. Giving or
loading keys checks both first, then replaces the held keys in one assignment, so a refused
call keeps the keys held before, and a thread signing a request meanwhile sees the old
pair or the new one, never half of each.
"""

import base64
from dataclasses import dataclass
from typing import Literal

from nacl.signing import SigningKey

from greenrobin_stocks._core import ClientState

# Any value a header carries unchanged, not only the ``rh-api-`` form Robinhood's docs show:
# older keys may take another form, which no public source describes.
_VISIBLE_ASCII = frozenset(chr(code) for code in range(ord("!"), ord("~") + 1))


@dataclass(frozen=True, repr=False, eq=False)
class CryptoApiKeys:
    """One client's Crypto Trading API keys, checked; its ``repr`` shows none of them.

    Attributes:
        api_key: The API key, as given.
        private_key: The private key's base64 text, as given, for saving.
        signing_key: The Ed25519 signing key built from the private key, once.
    """

    api_key: str
    private_key: str
    signing_key: SigningKey

    def __repr__(self) -> str:
        """Say that keys are held, and nothing of them."""
        return "CryptoApiKeys(<held>)"


@dataclass(frozen=True)
class KeyFault:
    """Why a key given or loaded can't be used, without its value.

    Attributes:
        name: The parameter or file field at fault.
        reason: What a usable value is.
    """

    name: Literal["api_key", "private_key"]
    reason: str


_API_KEY_FAULT = KeyFault(
    "api_key", "it must be the key Robinhood shows, non-empty visible ASCII characters"
)
_PRIVATE_KEY_FAULT = KeyFault(
    "private_key", "it must be the standard base64 text of a 32-byte Ed25519 private key"
)
# Each key's article and label, so the TypeError and the ValueError name it alike.
_LABELS = {"api_key": ("an", "API key"), "private_key": ("a", "private key")}


class CryptoTradingApiState:
    """The slot's state on one client: the keys it holds, ``None`` until it is given some.

    ``keys`` is replaced whole, by one assignment, never changed in place.
    """

    def __init__(self) -> None:
        """Start with no keys."""
        self.keys: CryptoApiKeys | None = None

    def __repr__(self) -> str:
        """Say whether keys are held, and nothing of them."""
        return f"CryptoTradingApiState(keys {'not ' if self.keys is None else ''}held)"


def _signing_key(private_key: str) -> SigningKey | None:
    """The signing key ``private_key`` is the strict standard base64 of, or ``None``."""
    try:
        seed = base64.b64decode(private_key, validate=True)
    except ValueError:  # binascii.Error, or a non-ASCII str
        return None
    if base64.b64encode(seed).decode("ascii") != private_key:
        return None
    try:
        return SigningKey(seed)
    except ValueError:  # PyNaCl's, for a seed that isn't 32 bytes
        return None


def check_keys(api_key: str, private_key: str) -> CryptoApiKeys | KeyFault:
    """Check two key texts, and return the keys they make or the first fault.

    The API key must be non-empty visible ASCII, the private key the canonical standard
    base64 text of a seed PyNaCl takes as an Ed25519 private key; nothing is stripped.
    Nothing raised while checking escapes, so no caller's exception can chain it.

    Args:
        api_key: The API key text.
        private_key: The private key text.

    Returns:
        The keys, or the fault naming the key that can't be used.
    """
    if not api_key or not _VISIBLE_ASCII.issuperset(api_key):
        return _API_KEY_FAULT
    signing_key = _signing_key(private_key)
    if signing_key is None:
        return _PRIVATE_KEY_FAULT
    return CryptoApiKeys(api_key, private_key, signing_key)


def build_keys(api_key: str, private_key: str) -> CryptoApiKeys:
    """Return the keys a caller gives, refusing a key that isn't one, naming the parameter.

    Args:
        api_key: The API key, as a caller gives it.
        private_key: The private key's base64 text, as a caller gives it.

    Returns:
        The checked keys.

    Raises:
        TypeError: ``api_key`` or ``private_key`` isn't a ``str``.
        ValueError: ``api_key`` or ``private_key`` isn't a usable key.
    """
    for name, value in (("api_key", api_key), ("private_key", private_key)):
        if not isinstance(value, str):  # pyright: ignore[reportUnnecessaryIsInstance] -- callers' values are unchecked
            label = _LABELS[name][1]
            msg = f"{name} must be a str: pass the {label} as a string, not {type(value).__name__}"
            raise TypeError(msg)
    result = check_keys(api_key, private_key)
    if isinstance(result, KeyFault):
        article, label = _LABELS[result.name]
        msg = f"{result.name} is not {article} {label}: {result.reason}"
        raise ValueError(msg)
    return result


def set_keys(state: ClientState, api_key: str, private_key: str) -> None:
    """Check the keys a caller gives and make them the client's, replacing any it held.

    Args:
        state: The client's state.
        api_key: The API key.
        private_key: The private key's base64 text.

    Raises:
        TypeError: As ``build_keys`` raises it; the keys held are kept.
        ValueError: As ``build_keys`` raises it; the keys held are kept.
    """
    state.get(CryptoTradingApiState).keys = build_keys(api_key, private_key)
