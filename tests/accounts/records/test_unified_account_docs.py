"""Where the CHANGELOG and the migration guide name the unified account read.

Structure only, not wording: each check finds a name in the section it belongs to. The
guide's ``info`` entry and the names it writes are held by ``tests/migration/test_guide.py``.
"""

import re
from pathlib import Path

import pytest

from tests.docs_build import WITHOUT_DOCS

ROOT = Path(__file__).parents[3]

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/ or CHANGELOG.md"),
]

ONE_ACCOUNT = "### Read holdings and account profiles as models of one account"


def section(text: str, heading: str) -> str:
    """The body under ``heading`` up to the next heading of its level or above."""
    level = len(heading.split(" ", 1)[0])
    body = text.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"^#{{1,{level}}} ", body, maxsplit=1, flags=re.MULTILINE)[0]


def release_notes(heading: str) -> str:
    """The body under ``heading`` in the 4.0.0 section, which made the rename."""
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    release = re.search(r"^## \[4\.0\.0\][^\n]*$", changelog, flags=re.MULTILINE)
    assert release is not None
    return section(section(changelog, release.group(0)), heading)


def test_the_4_0_0_removed_section_doesnt_name_load_phoenix_account():
    assert "`load_phoenix_account`" not in release_notes("### Removed")


# A code span opening on the name, so the call form `load_unified_account(...)` counts too.
@pytest.mark.parametrize("name", ["load_unified_account", "UnifiedAccount"])
def test_the_4_0_0_changed_section_names_the_read_and_its_model(name: str):
    assert re.search(rf"`{name}\b", release_notes("### Changed"))


def test_the_guides_one_account_section_calls_load_unified_account():
    guide = (ROOT / "docs" / "migrating.md").read_text(encoding="utf-8")

    assert "rh.load_unified_account(" in section(guide, ONE_ACCOUNT)
