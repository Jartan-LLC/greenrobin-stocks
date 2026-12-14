"""``Session``'s named transitions: each sets ``synced`` by its rule, and only they set it.

Each transition is checked on a session holding a record, a dead pair and a synced pair that
differ, so a field it should keep and one it should set can't be confused. The last cases walk
the sessions package with ``ast``: no module but the state module passes ``synced``, by keyword,
by position or by unpacking.
"""

import ast
from collections.abc import Callable
from dataclasses import fields
from pathlib import Path

import pytest

import greenrobin_stocks._sessions as sessions_package
from greenrobin_stocks._sessions.state import LoginKind, Session
from tests.sessions.renewal_support import pair_record

pytestmark = pytest.mark.unit

RECORD = pair_record("acc-Tr1Ab2", "ref-Tr3Cd4")
DEAD = pair_record("acc-Tr5Ef6", "ref-Tr7Gh8")
SYNCED = pair_record("acc-Tr9Ij0", "ref-Tr2Kl3")
NEW = pair_record("acc-Tr4Mn5", "ref-Tr6Op7")
FILE = Path("sessions") / "robinhood.session.json"

SESSION_DIR = Path(sessions_package.__file__).parent
STATE_MODULE = "state.py"


def marked() -> Session:
    """A full login's session holding a record, a dead pair and a synced pair, all different."""
    return Session(RECORD, LoginKind.FULL, FILE, dead=DEAD, synced=SYNCED)


def as_fields(session: Session) -> dict[str, object]:
    return {field.name: getattr(session, field.name) for field in fields(session)}


# A new session: read from the file, or not yet synced


def test_a_session_read_from_the_file_is_a_stored_session_synced_to_its_record() -> None:
    session = Session.from_file(RECORD, FILE)

    assert as_fields(session) == {
        "record": RECORD,
        "kind": LoginKind.STORED_SESSION,
        "session_file": FILE,
        "dead": None,
        "synced": RECORD,
    }


@pytest.mark.parametrize("session_file", [FILE, None], ids=["storing", "storing-off"])
@pytest.mark.parametrize("kind", list(LoginKind))
def test_an_unsynced_session_has_no_synced_pair(kind: LoginKind, session_file: Path | None) -> None:
    session = Session.unsynced(RECORD, kind, session_file)

    assert as_fields(session) == {
        "record": RECORD,
        "kind": kind,
        "session_file": session_file,
        "dead": None,
        "synced": None,
    }


# Changes of a session


def test_a_saved_session_is_synced_to_its_own_record_and_keeps_the_rest() -> None:
    session = marked().saved()

    assert as_fields(session) == {**as_fields(marked()), "synced": RECORD}


def test_an_adopted_pair_becomes_the_record_and_the_synced_pair_and_clears_the_dead_one() -> None:
    session = marked().adopted(NEW)

    assert as_fields(session) == {**as_fields(marked()), "record": NEW, "dead": None, "synced": NEW}


def test_a_rotated_pair_becomes_the_record_and_clears_the_dead_one_keeping_the_synced_pair() -> (
    None
):
    session = marked().rotated(NEW)

    assert as_fields(session) == {**as_fields(marked()), "record": NEW, "dead": None}


def test_a_pair_marked_dead_keeps_the_record_and_the_synced_pair() -> None:
    session = marked().marked_dead(NEW)

    assert as_fields(session) == {**as_fields(marked()), "dead": NEW}


CHANGES: dict[str, Callable[[Session], Session]] = {
    "saved": Session.saved,
    "adopted": lambda session: session.adopted(NEW),
    "rotated": lambda session: session.rotated(NEW),
    "marked-dead": lambda session: session.marked_dead(NEW),
}


@pytest.mark.parametrize("change", list(CHANGES.values()), ids=list(CHANGES))
def test_a_change_returns_a_new_session_and_leaves_the_old_one(
    change: Callable[[Session], Session],
) -> None:
    before = marked()

    after = change(before)

    assert after is not before
    assert as_fields(before) == as_fields(marked())


# Only the state module sets ``synced``


# A positional argument at ``synced``'s place among ``Session``'s fields sets it.
SYNCED_POSITION = [field.name for field in fields(Session)].index("synced")
SETTERS = {"Session", "replace"}


def called_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def passes_synced(call: ast.Call) -> bool:
    """Whether ``call`` may set ``synced``: by keyword, by position or by unpacking."""
    if any(keyword.arg == "synced" for keyword in call.keywords):
        return True
    name = called_name(call)
    if name not in SETTERS:
        return False
    if any(keyword.arg is None for keyword in call.keywords):
        return True
    return name == "Session" and (
        len(call.args) > SYNCED_POSITION or any(isinstance(arg, ast.Starred) for arg in call.args)
    )


def synced_settings(source: str) -> list[int]:
    """The lines of each call in ``source`` that may set ``synced``."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call) and passes_synced(node)
    ]


def test_no_sessions_module_but_the_state_module_passes_synced() -> None:
    found = {
        path.name: lines
        for path in sorted(SESSION_DIR.glob("*.py"))
        if path.name != STATE_MODULE
        if (lines := synced_settings(path.read_text(encoding="utf-8")))
    }

    assert found == {}


@pytest.mark.parametrize(
    "source",
    [
        "Session(record, kind, path, synced=record)",
        "replace(current, synced=renewed)",
        "dataclasses.replace(current, record=found, synced=found)",
        "Session(record, kind, path, None, record)",
        "state.Session(*parts)",
        "Session(**parts)",
        "replace(current, **changes)",
    ],
)
def test_the_walk_finds_each_way_of_passing_synced(source: str) -> None:
    assert synced_settings(source) == [1]


@pytest.mark.parametrize(
    "source",
    [
        "Session(record, kind, path, dead)",
        "replace(current, dead=record)",
        "report(*parts, **details)",
    ],
)
def test_the_walk_passes_a_call_that_leaves_synced(source: str) -> None:
    assert synced_settings(source) == []


def test_the_state_module_is_where_synced_is_set() -> None:
    assert synced_settings((SESSION_DIR / STATE_MODULE).read_text(encoding="utf-8"))
