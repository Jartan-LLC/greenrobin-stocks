"""One session's record, and the rules a record built from JSON follows.

The rules hold for the login's answer, the refresh's answer and the session file alike:
``text`` for its strings (the verification reads its answers with it too), ``lifetime`` for
its ``expires_in``, and ``SessionRecord.authorization`` for the ``Authorization`` header it
gives. ``TokenAnswer`` reads a login's or a refresh's answer by them, once for both; each
caller applies its own requirement. This module imports no other module of the sessions
package, so each of them can.
"""

from dataclasses import dataclass, field
from typing import cast


@dataclass(frozen=True, slots=True)
class SessionRecord:
    """One session: the tokens and what is known of their age, as the session file holds them.

    ``None`` marks an absent value. A token login's file holds only the token type and the
    three tokens, so its age and its username are unknown.

    Attributes:
        token_type: The tokens' type, such as ``Bearer``.
        access_token: The access token, absent after a login from a refresh token alone.
        refresh_token: The refresh token.
        device_token: The device token the tokens were issued to.
        issued_at: When the tokens were issued, in seconds since the epoch on the saving
            client's clock.
        expires_in: The access token's lifetime from ``issued_at``, in seconds.
        scope: The tokens' scope.
        username: The username the full login that made the session was given; absent after
            a token login.
    """

    token_type: str
    # Every token stays out of the repr, so a record or ``Session`` printed by a log or a
    # traceback shows none.
    access_token: str | None = field(repr=False)
    refresh_token: str | None = field(repr=False)
    device_token: str | None = field(repr=False)
    issued_at: float | None
    expires_in: int | None
    scope: str | None
    # Kept out of the repr as the tokens are: it is half of the account's credentials.
    username: str | None = field(repr=False)

    def same_pair(self, other: "SessionRecord") -> bool:
        """Whether ``other`` holds the same access and refresh tokens as this record."""
        return (self.access_token, self.refresh_token) == (other.access_token, other.refresh_token)

    def authorization(self) -> str | None:
        """Return the ``Authorization`` header this record gives.

        Returns:
            The token type and the access token, or ``None`` when there is no access token.
        """
        if self.access_token is None:
            return None
        return f"{self.token_type} {self.access_token}"


def text(value: object, *path: str) -> str | None:
    """Return the non-empty ``str`` at ``path`` through nested JSON objects, or ``None``.

    Args:
        value: The JSON value.
        *path: The keys to follow; none reads ``value`` itself.

    Returns:
        The string, or ``None`` when a level isn't an object or the value isn't a non-empty
        ``str``.
    """
    for key in path:
        if not isinstance(value, dict):
            return None
        value = cast("dict[str, object]", value).get(key)
    return value if isinstance(value, str) and value else None


def lifetime(value: object) -> int | None:
    """Return ``value`` as an ``expires_in``, or ``None`` when it isn't one.

    Args:
        value: The JSON value.

    Returns:
        ``value`` when it is an ``int`` of at least 1, not a ``bool`` and not too large for a
        float, else ``None``. One too large for a float would make every clock check that
        adds it to a time raise ``OverflowError``, so it reads as no lifetime.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    try:
        float(value)
    except OverflowError:
        return None
    return value


@dataclass(frozen=True, slots=True)
class TokenAnswer:
    """The fields of a token answer, a login's or a refresh's, read by the rules above.

    Attributes:
        token_type: The answer's token type.
        access_token: The access token.
        refresh_token: The refresh token.
        expires_in: The access token's lifetime, by ``lifetime``.
        scope: The tokens' scope.
    """

    token_type: str | None
    access_token: str | None = field(repr=False)
    refresh_token: str | None = field(repr=False)
    expires_in: int | None
    scope: str | None

    @classmethod
    def read(cls, answer: object) -> "TokenAnswer":
        """Read a token answer; one that isn't a JSON object reads as holding no field.

        Args:
            answer: The answer's decoded JSON value.

        Returns:
            Its fields, each ``None`` where absent or unusable.
        """
        value = cast("dict[str, object]", answer) if isinstance(answer, dict) else {}
        return cls(
            token_type=text(value, "token_type"),
            access_token=text(value, "access_token"),
            refresh_token=text(value, "refresh_token"),
            expires_in=lifetime(value.get("expires_in")),
            scope=text(value, "scope"),
        )

    def record(
        self, *, token_type: str, device_token: str | None, issued_at: float, username: str | None
    ) -> SessionRecord:
        """Build the session record these fields give, with what the answer doesn't carry.

        Args:
            token_type: The record's token type: the answer's, or the caller's fallback.
            device_token: The device token the tokens were issued to.
            issued_at: When the request that brought the answer was sent.
            username: The username the session records, or ``None``.

        Returns:
            The record.
        """
        return SessionRecord(
            token_type=token_type,
            access_token=self.access_token,
            refresh_token=self.refresh_token,
            device_token=device_token,
            issued_at=issued_at,
            expires_in=self.expires_in,
            scope=self.scope,
            username=username,
        )
