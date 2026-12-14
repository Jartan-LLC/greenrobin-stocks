"""Replies for the troubleshooting page: its logging program logs in with a password.

The login is answered by the suite's synthetic token answer, and the program sends nothing
else.
"""

from collections.abc import Mapping

from tests.conftest import HttpMock
from tests.examples.runner import Registration
from tests.harness import ScriptedStream
from tests.sessions.support import TOKEN_URL, token_answer


def answer_login(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer one password login's token POST."""
    http.post(TOKEN_URL, json=token_answer())


REPLIES: Mapping[str, Registration] = {"logging-debug": answer_login}
