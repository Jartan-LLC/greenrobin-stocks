"""Replies for the getting-started page: its Client and AsyncClient programs.

Both run the same first program, so they take ``replies.readme``'s registration for it.
"""

from collections.abc import Mapping

from tests.examples.replies.readme import answer_first_program
from tests.examples.runner import Registration

REPLIES: Mapping[str, Registration] = {
    "first-program-client": answer_first_program,
    "first-program-async": answer_first_program,
}
