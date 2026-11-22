"""The authentication guide, ``docs/authentication.md``: it builds into the site, it has its
sections in order, every client name it uses exists on both clients, it states what the code
does, and it holds no credential.
"""

import ast
import builtins
import importlib.util
import inspect
import re
import subprocess
import sys
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, LoginKind, LoginState
from greenrobin_stocks._sessions import login, renewal, state, verification
from greenrobin_stocks._sessions.store import LOCK_RETRY_SECONDS
from tests.sessions import support

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[2]
DOCS = ROOT / "docs"
PAGE = DOCS / "authentication.md"

# The login sections, in order. Other sections may sit among these.
SECTIONS = (
    "Logging in",
    "The CAPTCHA token",
    "Logging in without approval",
    "The session file",
    "Logging out",
    "Why mfa_code is gone",
)

# Every client method the page names, with the parameters of it the page names;
# ``__init__`` holds the constructor settings it names.
CLIENT_NAMES: dict[str, tuple[str, ...]] = {
    "login": ("username", "password", "gr_token", "force_sms"),
    "login_with_tokens": ("access_token", "refresh_token", "device_token", "token_type"),
    "logout": (),
    "get_login_state": (),
    "__init__": ("session_path", "session_name", "store_session", "expires_in", "scope"),
}
# Names the page uses in code spans that are attributes of what the clients return or raise.
ATTRIBUTES: dict[str, object] = {
    "logged_in": LoginState,
    "kind": LoginState,
    "session_file": LoginState,
    "status": greenrobin_stocks.RequestFailedError,
    "body": greenrobin_stocks.RequestFailedError,
    "step": greenrobin_stocks.VerificationTimeoutError,
}
REMOVED = ("mfa_code",)

REQUIRED_TERMS = (
    "mfa_code",
    "TypeError",
    "0600",
    "0700",
    "gr_token",
    "force_sms",
    "login_with_tokens",
    "robinhood<session_name>.session.json",
)

PLANTED = (
    support.PLANTED_PASSWORD,
    support.PLANTED_ACCESS_TOKEN,
    support.PLANTED_REFRESH_TOKEN,
    support.PLANTED_DEVICE_TOKEN,
    support.PLANTED_GR_TOKEN,
    support.PLANTED_SMS_CODE,
    support.USERNAME,
)
# A real token is a long run of token characters; a device token is a UUID.
TOKEN_SHAPES = (
    re.compile(r"[A-Za-z0-9_\-.~+/=]{40,}"),
    re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"),
)

SNAKE = re.compile(r"[a-z][a-z0-9_]*")
CAP_WORDS = re.compile(r"[A-Z][A-Za-z0-9]*")
LOGIN_KIND = re.compile(r"LoginKind\.([A-Z_]+)")


def page_text() -> str:
    return PAGE.read_text(encoding="utf-8")


def headings(text: str, level: int) -> list[str]:
    return re.findall(rf"^{'#' * level} (.+)$", text, re.MULTILINE)


def own_sections(text: str) -> str:
    """The login sections, from the first up to the heading after the last.

    The other sections are checked by their own guide tests.
    """
    titles = headings(text, 2)
    later = titles[titles.index(SECTIONS[-1]) + 1 :]
    start = text.index(f"\n## {SECTIONS[0]}\n")
    end = text.index(f"\n## {later[0]}\n") if later else len(text)
    return text[start:end]


def code_blocks(text: str, language: str) -> list[str]:
    return re.findall(rf"^```{language}\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)


def prose(text: str) -> str:
    """The page without its fenced code blocks."""
    return re.sub(r"^```.*?^```$", "", text, flags=re.MULTILINE | re.DOTALL)


def code_spans(text: str) -> list[str]:
    return re.findall(r"`([^`\n]+)`", prose(text))


def parameters(cls: type, method: str) -> list[str]:
    return list(inspect.signature(getattr(cls, method)).parameters)


def client_calls(source: str) -> list[tuple[str, list[str]]]:
    """Each client call in an example: ``(method, keyword names)``; a constructor is ``__init__``."""
    calls: list[tuple[str, list[str]]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        keywords = [keyword.arg for keyword in node.keywords if keyword.arg is not None]
        func = node.func
        if func.attr in {"Client", "AsyncClient"}:
            calls.append(("__init__", keywords))
        elif isinstance(func.value, ast.Name) and func.value.id == "rh":
            calls.append((func.attr, keywords))
    return calls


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
    assert tmp_path.joinpath("authentication.html").is_file()
    assert 'href="authentication.html"' in tmp_path.joinpath("index.html").read_text(
        encoding="utf-8"
    )


def test_the_index_reaches_the_page_through_its_glob_not_by_name():
    index = DOCS.joinpath("index.md").read_text(encoding="utf-8")

    toctree = re.search(r"^```\{toctree\}\n(.*?)^```$", index, re.MULTILINE | re.DOTALL)

    assert toctree is not None
    assert ":glob:" in toctree.group(1)
    assert "authentication" not in toctree.group(1)


# One title and the sections, in order


def test_the_page_has_one_title_and_the_sections_in_order():
    text = page_text()
    found = headings(text, 2)

    assert len(headings(text, 1)) == 1
    assert [title for title in found if title in SECTIONS] == list(SECTIONS)


@pytest.mark.parametrize("term", REQUIRED_TERMS)
def test_the_page_states_each_required_term(term: str):
    assert term in page_text()


# Every method and parameter it names exists on both clients


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=lambda cls: cls.__name__)
@pytest.mark.parametrize("method", list(CLIENT_NAMES))
def test_every_named_method_and_parameter_exists_on_both_clients(cls: type, method: str):
    assert set(CLIENT_NAMES[method]) <= set(parameters(cls, method))


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=lambda cls: cls.__name__)
def test_no_login_on_either_client_takes_a_removed_parameter(cls: type):
    for method in ("login", "login_with_tokens"):
        assert not set(REMOVED) & set(parameters(cls, method)), method


def test_every_named_method_and_parameter_is_on_the_page():
    spans = code_spans(page_text())

    for method, names in CLIENT_NAMES.items():
        if method != "__init__":
            assert method in spans, method
        for name in names:
            assert name in spans or f"{name}=" in page_text(), name


def test_every_lower_case_name_in_a_code_span_is_one_the_test_checks():
    known = (
        set(CLIENT_NAMES)
        | {name for names in CLIENT_NAMES.values() for name in names}
        | set(ATTRIBUTES)
        | set(REMOVED)
    )
    # Built-in names such as ``str`` name Python's own types.
    spans = {span for span in code_spans(own_sections(page_text())) if not hasattr(builtins, span)}

    unchecked = {span for span in spans if SNAKE.fullmatch(span)} - known

    assert not unchecked


def test_every_attribute_the_page_names_exists():
    state_fields = set(inspect.signature(LoginState).parameters)
    timeout = greenrobin_stocks.VerificationTimeoutError("app approval")
    refused = greenrobin_stocks.RequestRefusedError(method="POST", url=support.TOKEN_URL)

    for name, owner in ATTRIBUTES.items():
        if owner is LoginState:
            assert name in state_fields, name
        elif owner is greenrobin_stocks.VerificationTimeoutError:
            assert hasattr(timeout, name), name
        else:
            assert hasattr(refused, name), name


def test_every_class_in_a_code_span_is_exported_or_built_in():
    spans = {span for span in code_spans(page_text()) if CAP_WORDS.fullmatch(span)}

    unknown = {
        span
        for span in spans
        if span not in greenrobin_stocks.__all__
        and not hasattr(builtins, span)
        and span != state.AUTHORIZATION
    }

    assert spans
    assert not unknown


def test_every_login_kind_the_page_names_is_a_member():
    kinds = set(LOGIN_KIND.findall(page_text()))

    assert kinds == {member.name for member in LoginKind}


def test_every_client_call_in_the_examples_uses_only_checked_names():
    own = own_sections(page_text())
    calls = [call for block in code_blocks(own, "python") for call in client_calls(block)]

    assert {method for method, _ in calls} >= {"__init__", "login", "login_with_tokens", "logout"}
    for method, keywords in calls:
        assert method in CLIENT_NAMES, method
        assert set(keywords) <= set(CLIENT_NAMES[method]), (method, keywords)


# The constants and messages the page states are the code's


def seconds(value: float) -> str:
    return f"{value:g} seconds"


@pytest.mark.parametrize(
    "stated",
    [
        verification.APPROVE_IN_APP % verification.APPROVAL_SECONDS,
        f"`{verification.APPROVED}`",
        login.NO_CAPTCHA,
        f"every {seconds(verification.APPROVAL_POLL_SECONDS)}",
        f"within {seconds(verification.APPROVAL_SECONDS)}",
        f"up to {seconds(verification.COMPLETION_SECONDS)}",
        f"the {seconds(verification.CODE_SECONDS)}",
        f"after {seconds(login.RELOGIN_WAITS[0])}",
        f"after {login.RELOGIN_WAITS[1]:g} and {seconds(login.RELOGIN_WAITS[2])}",
        f"every {seconds(LOCK_RETRY_SECONDS)}",
        f"but at least {seconds(renewal.KEEP_ALIVE_RETRY_SECONDS)}",
        f"or {seconds(renewal.KEEP_ALIVE_RETRY_SECONDS)} when it gives none",
    ],
)
def test_the_page_states_the_codes_waits_and_messages(stated: str):
    assert stated in " ".join(page_text().split())


# Constraints: placeholders only, nothing shaped like a credential


def test_the_page_holds_no_planted_value():
    text = page_text()

    assert [value for value in PLANTED if value in text] == []


def test_the_page_holds_no_token_shaped_string():
    text = page_text()

    assert [match for shape in TOKEN_SHAPES for match in shape.findall(text)] == []


def test_the_examples_log_in_with_placeholder_credentials():
    credentials: list[str] = []
    for block in code_blocks(page_text(), "python"):
        for node in ast.walk(ast.parse(block)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"login", "login_with_tokens"}
            ):
                values = [*node.args, *(keyword.value for keyword in node.keywords)]
                credentials += [
                    value.value
                    for value in values
                    if isinstance(value, ast.Constant) and isinstance(value.value, str)
                ]

    assert credentials
    assert [value for value in credentials if not re.fullmatch(r"<[a-z-]+>", value)] == []
