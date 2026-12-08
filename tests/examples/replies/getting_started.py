"""Replies for the getting-started page: its Client and AsyncClient programs.

Both run the README quick start's calls, so they take its registration.
"""

from collections.abc import Callable, Mapping

from tests.conftest import HttpMock
from tests.examples.replies.readme import answer_first_program

REPLIES: Mapping[int, Callable[[HttpMock], None]] = {
    1: answer_first_program,
    2: answer_first_program,
}
