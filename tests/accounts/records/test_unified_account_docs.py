"""Where the CHANGELOG and the migration guide name the unified account read.

Structure only, not wording: each check finds a name in the section it belongs to. The
guide's ``info`` entry and the names it writes are held by ``tests/migration/test_guide.py``.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]

pytestmark = [
    pytest.mark.unit,
    # Keyed to the site's conf.py, for the reason tests/client/test_reference_page.py gives.
    pytest.mark.skipif(
        not (ROOT / "docs" / "conf.py").is_file(),
        reason="the sdist ships no docs/ or CHANGELOG.md",
    ),
]

ONE_ACCOUNT = "### Read holdings and account profiles as models of one account"


def section(text: str, heading: str) -> str:
    """The body under ``heading`` up to the next heading of its level or above."""
    level = len(heading.split(" ", 1)[0])
    body = text.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"^#{{1,{level}}} ", body, maxsplit=1, flags=re.MULTILINE)[0]


def unreleased(heading: str) -> str:
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    return section(section(changelog, "## [Unreleased]"), heading)


def test_the_unreleased_removed_section_no_longer_names_load_phoenix_account():
    assert "`load_phoenix_account`" not in unreleased("### Removed")


# A code span opening on the name, so the call form `load_phoenix_account(...)` counts too.
@pytest.mark.parametrize("name", ["load_phoenix_account", "UnifiedAccount"])
def test_the_unreleased_added_section_names_the_read_and_its_model(name: str):
    assert re.search(rf"`{name}\b", unreleased("### Added"))


def test_the_guides_one_account_section_calls_load_phoenix_account():
    guide = (ROOT / "docs" / "migrating.md").read_text(encoding="utf-8")

    assert "rh.load_phoenix_account(" in section(guide, ONE_ACCOUNT)
