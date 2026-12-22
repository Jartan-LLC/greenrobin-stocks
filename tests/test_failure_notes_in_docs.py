"""The docs quote each failure note word for word as the exception carries it.

The API convention page and the error guide quote the notes ``noting_outcome`` adds, so a user
can find the text of their traceback there. Each quote is pinned to its constant as the note
renders it, with the pages' line wrapping collapsed, so rewording a note fails here until the
pages follow.
"""

from pathlib import Path

import pytest

from greenrobin_stocks._banking._internal_transfers import routine as internal_transfers
from greenrobin_stocks._banking._transfers.routines import TRANSFER_OUTCOME
from greenrobin_stocks._crypto_trading_api.raw_requests import _RAW_POST_OUTCOME
from greenrobin_stocks._request.entries import CANCEL_OUTCOME, PLACED_OUTCOME

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[1]
CONVENTION_PAGE = ROOT / "docs" / "api-convention.md"
ERROR_GUIDE = ROOT / "tests" / "examples" / "pages" / "error-handling.md"

QUOTED = {
    CONVENTION_PAGE: (
        PLACED_OUTCOME,
        TRANSFER_OUTCOME,
        internal_transfers.OUTCOME,
        _RAW_POST_OUTCOME,
        CANCEL_OUTCOME,
    ),
    ERROR_GUIDE: (_RAW_POST_OUTCOME, CANCEL_OUTCOME),
}


def as_noted(outcome: str) -> str:
    """``outcome`` as ``noting_outcome`` adds it: capitalised, with a full stop."""
    return f"{outcome[:1].upper()}{outcome[1:]}."


def unwrapped(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.parametrize(
    ("page", "outcome"),
    [(page, outcome) for page, outcomes in QUOTED.items() for outcome in outcomes],
    ids=lambda value: value.name if isinstance(value, Path) else value[:30],
)
def test_the_page_quotes_the_note_as_the_exception_carries_it(page: Path, outcome: str):
    assert as_noted(outcome) in unwrapped(page.read_text(encoding="utf-8"))
