"""The logging-standard page, ``docs/logging.md``: it builds into the site, and it states
the request path's records, the never-logged values and the leak check as the code has them.
The sdist ships no ``docs/``, so the module is skipped there.
"""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

from greenrobin_stocks._request import attempt, errors
from greenrobin_stocks._request.redaction import redacted_url

ROOT = Path(__file__).parents[2]
DOCS = ROOT / "docs"
PAGE = DOCS / "logging.md"

# Skips as tests/client/test_reference_page.py does, which says why it is keyed to conf.py.
pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(not (DOCS / "conf.py").is_file(), reason="the sdist ships no docs/"),
]

SECTIONS = (
    "Configuring logging",
    "Loggers",
    "Levels",
    "What the request path logs",
    "Never logged",
    "httpx2 and httpcore2",
    "Writing messages",
    "Proving a path clean",
)
REDACTION_EXAMPLE = (
    "https://api.robinhood.com/accounts/5QR00000/?nonzero=true",
    "https://api.robinhood.com/accounts/{id}/",
)
NEVER_LOGGED = (
    "tokens",
    "`Authorization` header",
    "passwords",
    "MFA secret",
    "device token",
)


def page_text() -> str:
    return PAGE.read_text(encoding="utf-8")


def headings(text: str, level: int) -> list[str]:
    return re.findall(rf"^{'#' * level} (.+)$", text, re.MULTILINE)


def section(text: str, title: str) -> str:
    """The body of the ``##`` section ``title``, up to the next ``##`` heading."""
    start = text.index(f"\n## {title}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


# The page is in the site's navigation, built with warnings as errors


@pytest.mark.skipif(
    importlib.util.find_spec("sphinx") is None,
    reason="Sphinx is in the docs dependency group (uv sync --group docs)",
)
def test_the_site_builds_with_the_page_linked_from_the_index(tmp_path: Path):
    result = subprocess.run(  # noqa: S603 -- runs this interpreter's Sphinx on docs/
        [sys.executable, "-m", "sphinx", "-W", "-q", "-b", "html", str(DOCS), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert tmp_path.joinpath("logging.html").is_file()
    assert 'href="logging.html"' in tmp_path.joinpath("index.html").read_text(encoding="utf-8")


def test_the_index_reaches_the_page_through_its_glob_not_by_name():
    index = DOCS.joinpath("index.md").read_text(encoding="utf-8")

    assert ":glob:" in index
    assert "logging" not in index


# The outline, in order


def test_the_page_has_one_title_and_its_sections_in_order():
    text = page_text()

    assert len(headings(text, 1)) == 1
    assert headings(text, 2) == list(SECTIONS)


# What the request path logs, as the code logs it


@pytest.mark.parametrize(
    "template",
    [attempt.SENT, attempt.SEND_FAILED, attempt.RESENDING, attempt.RETRYING],
    ids=["SENT", "SEND_FAILED", "RESENDING", "RETRYING"],
)
def test_the_page_states_each_record_message(template: str):
    assert f"`{template}`" in section(page_text(), "What the request path logs")


@pytest.mark.parametrize(
    "kind",
    [errors.RequestTimeoutError, errors.ConnectionFailedError, errors.UnexpectedResponseError],
    ids=lambda kind: kind.__name__,
)
def test_the_page_names_each_failure_kind_as_the_record_writes_it(
    kind: type[errors.RequestFailedError],
):
    phrase = kind._phrase.lower()

    assert f'"{phrase}"' in section(page_text(), "What the request path logs")


def test_the_page_names_the_record_logger_and_the_package_logger():
    text = page_text()

    assert f"`{attempt.logger.name}`" in section(text, "Loggers")
    assert 'logging.getLogger("greenrobin_stocks").setLevel(logging.DEBUG)' in section(
        text, "Configuring logging"
    )


def test_the_page_says_no_handler_is_added_and_python_writes_warnings_to_stderr():
    configuring = section(page_text(), "Configuring logging")

    assert "`NullHandler`" in configuring
    assert "stderr" in configuring


# The never-logged values and the redaction rule


def test_the_page_lists_every_never_logged_value():
    never_logged = section(page_text(), "Never logged")

    for value in NEVER_LOGGED:
        assert value in never_logged, value


def test_the_page_lists_the_signed_headers_as_never_logged():
    never_logged = section(page_text(), "Never logged")

    assert "`x-api-key`" in never_logged
    assert "`x-signature`" in never_logged


def test_the_redaction_example_is_on_the_page_and_is_what_the_rule_gives():
    before, after = REDACTION_EXAMPLE
    never_logged = section(page_text(), "Never logged")

    assert redacted_url(before) == after
    assert f"`{before}`" in never_logged
    assert f"`{after}`" in never_logged


# How a contributor calls the leak check


def test_the_page_shows_the_leak_check_import_with_and_without_pytest_raises():
    proving = section(page_text(), "Proving a path clean")

    assert "from tests.request.leak_check import leak_check" in proving
    assert "with leak_check(" in proving
    assert "check.inspect(excinfo.value)" in proving
    assert "pytest.raises(" in proving
