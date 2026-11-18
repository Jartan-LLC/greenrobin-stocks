"""Replies for the troubleshooting page: its logging program logs in with a password.

The login is answered by the suite's synthetic token answer, and the program sends nothing
else.
"""

from collections.abc import Callable, Mapping

from tests.conftest import HttpMock
from tests.sessions.support import TOKEN_URL, token_answer


def answer_login(http: HttpMock) -> None:
    """Answer one password login's token POST."""
    http.post(TOKEN_URL, json=token_answer())


REPLIES: Mapping[int, Callable[[HttpMock], None]] = {1: answer_login}
