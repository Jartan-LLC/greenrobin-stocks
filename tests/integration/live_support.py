"""The live suite's renewal check and readers of its entry module, for it and its offline tests.

The offline tests read ``test_live.py``'s source rather than import it, so no module imports a
test module.
"""

import ast
from pathlib import Path

from greenrobin_stocks._sessions.record import SessionRecord

LIVE_FILE = Path(__file__).with_name("test_live.py")


def _live_module() -> ast.Module:
    return ast.parse(LIVE_FILE.read_text(encoding="utf-8"))


def live_docstring() -> str:
    """The live entry module's docstring."""
    return ast.get_docstring(_live_module(), clean=False) or ""


def live_marker() -> str:
    """The source of the live entry module's ``pytestmark`` value, or ``""`` without one."""
    for node in _live_module().body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "pytestmark" for target in node.targets
        ):
            return ast.unparse(node.value)
    return ""


def pair_rotated(before: SessionRecord, after: SessionRecord, saved: SessionRecord | None) -> bool:
    """Whether a renewal rotated the pair, and the session file holds the new one.

    Args:
        before: The client's record before the renewal.
        after: The client's record after it.
        saved: The session file's record after it, or ``None`` when there is none.

    Returns:
        True when both tokens changed and ``saved`` holds ``after``'s pair.
    """
    return (
        before.access_token != after.access_token
        and before.refresh_token != after.refresh_token
        and saved is not None
        and saved.same_pair(after)
    )
