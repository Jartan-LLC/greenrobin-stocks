"""Reading one client method's part of the reference page that ``reference_page`` builds."""

import re

from tests.client.reference_page_support import words

METHOD = re.compile(r"^   (?:async )?(\w+)\(", re.MULTILINE)


def method_text(section: str, name: str) -> str:
    """The part of a client's section documenting ``name``, up to the next method."""
    starts = {match.group(1): match.start() for match in METHOD.finditer(section)}
    begin = starts[name]
    end = min((start for start in starts.values() if start > begin), default=len(section))
    return words(section[begin:end])
