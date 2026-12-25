"""The request failure docs list every case the code has, and state the status rule once.

The may-have-acted status rule is the one ``noting_outcome`` applies: the statuses whose
refusal gets the note are read from it here, folded into classes such as ``5xx``, and the error
guide's "When an order may have been placed" names each class in one paragraph, the only
paragraph of the guide's request passages that names ``408``. R-9 and the two exceptions point
to that section and name no status. The section's anchor, which every stock and option placement's
docstring links, is its heading's. ``CLIENT_DOC``, ``RequestRefusedError`` and
``UnexpectedResponseError`` name each case the request path raises.
These are structure checks: names and numbers, not phrasing.
"""

import inspect
import re
from pathlib import Path

import pytest

from greenrobin_stocks import (
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import Routine
from greenrobin_stocks._request.attempt import _BODY_METHODS  # pyright: ignore[reportPrivateUsage]
from greenrobin_stocks._request.entries import noting_outcome
from greenrobin_stocks._request.settings import CLIENT_DOC
from tests.docstring_raises import MAY_HAVE_BEEN_PLACED_FRAGMENT
from tests.request.support import URL

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "tests" / "examples" / "pages" / "error-handling.md"
CONVENTION = ROOT / "docs" / "api-convention.md"

RULE_HEADING = "When an order may have been placed"
RULE_ANCHOR = f"error-handling.md#{MAY_HAVE_BEEN_PLACED_FRAGMENT}"
# The guide's request passages, by heading.
REQUEST_HEADINGS = (
    "Which exception to catch",
    RULE_HEADING,
    "RequestRefusedError",
    "UnexpectedResponseError",
)
# The statuses the rule's statement alone names.
RULE_STATUSES = ("408", "409", "5xx")
OFFICIAL_API = "Crypto Trading API"


def _refused(status: int) -> Routine[None]:
    yield from ()
    raise RequestRefusedError(method="POST", url=URL, status=status)


def _noted(status: int) -> bool:
    """Whether ``noting_outcome`` notes a POST's refusal with ``status``."""
    with pytest.raises(RequestRefusedError) as raised:
        next(noting_outcome(_refused(status), URL, "the synthetic outcome"))
    return bool(getattr(raised.value, "__notes__", []))


def _noted_classes() -> set[str]:
    """The noted refusal statuses, a whole hundred as ``3xx``, any other by its number."""
    classes: set[str] = set()
    for hundred in range(300, 600, 100):
        noted = [status for status in range(hundred, hundred + 100) if _noted(status)]
        if len(noted) == 100:
            classes.add(f"{hundred // 100}xx")
        else:
            classes.update(str(status) for status in noted)
    return classes


def _flat(text: str) -> str:
    return " ".join(text.split())


def _names(text: str, token: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(token)}(?![\w-])", text) is not None


def _section(lines: list[str], heading: str) -> list[str]:
    """The lines under the Markdown heading ``heading``, up to the next heading."""
    starts = [i for i, line in enumerate(lines) if re.fullmatch(rf"#+ {re.escape(heading)}", line)]
    assert len(starts) == 1, heading
    body: list[str] = []
    fenced = False
    for line in lines[starts[0] + 1 :]:
        if line.startswith("```"):
            fenced = not fenced
        elif line.startswith("#") and not fenced:
            break
        body.append(line)
    return body


def _anchored_headings(lines: list[str]) -> dict[str, str]:
    """Each heading MyST gives an anchor (``myst_heading_anchors = 3``), by its anchor.

    The anchor is GitHub's slug, as ``myst_parser.slugs.github_slugify`` writes it.
    """
    anchors: dict[str, str] = {}
    fenced = False
    for line in lines:
        if line.startswith("```"):
            fenced = not fenced
        elif (heading := re.fullmatch(r"#{1,3} (.+)", line)) and not fenced:
            text = heading.group(1)
            anchors[re.sub(r"[^\w\- ]", "", text.lower().replace(" ", "-"))] = text
    return anchors


def _paragraphs(lines: list[str]) -> list[str]:
    """The blank-line separated blocks of ``lines``, each flattened; a list is one block."""
    return [_flat(block) for block in "\n".join(lines).split("\n\n") if block.strip()]


def _guide_paragraphs(heading: str) -> list[str]:
    return _paragraphs(_section(GUIDE.read_text(encoding="utf-8").splitlines(), heading))


def _doc(cls: type) -> str:
    return _flat(inspect.cleandoc(cls.__doc__ or ""))


def test_the_noted_classes_are_the_rule_statuses_and_redirects() -> None:
    # GIVEN the statuses noting_outcome notes, folded into classes
    # THEN they are the redirects and the rule statuses, so the guide's check below names each
    assert _noted_classes() == {"3xx", *RULE_STATUSES}


def test_the_rule_anchor_is_the_guide_headings() -> None:
    # GIVEN the guide's headings, by anchor
    anchors = _anchored_headings(GUIDE.read_text(encoding="utf-8").splitlines())
    # THEN the anchor the docstrings and R-9 link is the rule heading's
    assert anchors.get(MAY_HAVE_BEEN_PLACED_FRAGMENT) == RULE_HEADING


def test_the_guide_states_the_status_rule_in_one_paragraph() -> None:
    # GIVEN the request passages' paragraphs that name a 408
    naming = [
        (heading, paragraph)
        for heading in REQUEST_HEADINGS
        for paragraph in _guide_paragraphs(heading)
        if _names(paragraph, "408")
    ]
    # THEN exactly one does, under the rule's heading, and it names every noted class
    assert [heading for heading, _ in naming] == [RULE_HEADING]
    rule = naming[0][1]
    assert {token for token in _noted_classes() if not _names(rule, token)} == set()


def test_r9_points_to_the_rule_and_names_no_status() -> None:
    # GIVEN R-9's section of the convention
    lines = CONVENTION.read_text(encoding="utf-8").splitlines()
    heading = next(line for line in lines if line.startswith("### R-9 "))
    r9 = _flat("\n".join(_section(lines, heading.removeprefix("### "))))
    # THEN it links the guide's section and leaves the statuses to it
    assert RULE_ANCHOR in r9
    assert [status for status in RULE_STATUSES if _names(r9, status)] == []


@pytest.mark.parametrize("cls", [RequestFailedError, RequestRefusedError])
def test_the_request_exceptions_point_to_the_rule(cls: type) -> None:
    doc = _doc(cls)
    assert RULE_HEADING in doc
    assert [status for status in RULE_STATUSES if _names(doc, status)] == []


def test_client_doc_names_the_401_resend_and_the_official_apis_redirects() -> None:
    # GIVEN CLIENT_DOC's sentences
    sentences = re.split(r"(?<=\.)\s+", _flat(CLIENT_DOC))
    sent_once = [s for s in sentences if all(method in s for method in _BODY_METHODS)]
    # THEN the one on a body-carrying request sent once excepts the 401 resend
    assert len(sent_once) == 1
    assert _names(sent_once[0], "401")
    # AND one sentence says what a redirect does to an official API request
    assert [s for s in sentences if OFFICIAL_API in s and "redirect" in s] != []


def test_request_refused_error_names_each_unfollowed_redirect() -> None:
    doc = _doc(RequestRefusedError)
    # A redirect without a Location, one carrying a body-method off Robinhood, and the
    # official API's, which follow none.
    assert "``Location``" in doc
    assert [method for method in sorted(_BODY_METHODS) if method not in doc] == []
    assert OFFICIAL_API in doc


def test_unexpected_response_error_names_each_paging_cause() -> None:
    doc = _doc(UnexpectedResponseError)
    # A cursor that isn't a non-empty string, and an official API read's link off its host
    # or path, beside the links off Robinhood and back to a page already read.
    assert _names(doc, "cursor")
    assert [s for s in re.split(r"(?<=\.)\s+", doc) if OFFICIAL_API in s and "``next``" in s]
