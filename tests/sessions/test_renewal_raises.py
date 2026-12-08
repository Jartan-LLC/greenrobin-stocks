"""Each routine a renewal's failure passes through documents every failure ``renew`` raises.

``renew``'s ``Raises:`` section is the list. The callers write it out again rather than
pointing to it, so a failure added to ``renew`` without its callers fails here. A caller may
name a subclass in place of the class ``renew`` names, as ``refresh_token`` names the
request path's two never-connected failures. A login whose stored session can't be renewed
goes on to a full login, so it raises no ``FullLoginRequiredError``.
"""

import builtins
import inspect
import re
from collections.abc import Callable

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._sessions import login, refresh, renewal

pytestmark = pytest.mark.unit

# An entry of a Google-style section: its name at the section's first indent.
ENTRY = re.compile(r"^    (\w+):")

CALLERS: dict[str, Callable[..., object]] = {
    "renewal.before_request": renewal.before_request,
    "renewal.after_unauthorized": renewal.after_unauthorized,
    "refresh.refresh_session": refresh.refresh_session,
    "login.run_login": login.run_login,
    "Client.refresh_token": Client.refresh_token,
    "AsyncClient.refresh_token": AsyncClient.refresh_token,
    "Client.login": Client.login,
    "AsyncClient.login": AsyncClient.login,
}
NOT_RAISED = {
    "login.run_login": {"FullLoginRequiredError"},
    "Client.login": {"FullLoginRequiredError"},
    "AsyncClient.login": {"FullLoginRequiredError"},
}


def raised(function: Callable[..., object]) -> set[type[BaseException]]:
    lines = (inspect.getdoc(function) or "").splitlines()
    assert "Raises:" in lines, f"{function.__qualname__} has no Raises section"
    names: list[str] = []
    for line in lines[lines.index("Raises:") + 1 :]:
        if line and not line.startswith(" "):
            break
        entry = ENTRY.match(line)
        if entry is not None:
            names.append(entry.group(1))
    return {getattr(greenrobin_stocks, name, None) or getattr(builtins, name) for name in names}


def test_the_reference_list_is_read_from_renew() -> None:
    reference = raised(renewal.renew)

    assert len(reference) >= 2
    assert all(issubclass(error, BaseException) for error in reference)


@pytest.mark.parametrize("caller", sorted(CALLERS))
def test_each_caller_documents_every_failure_renew_raises(caller: str) -> None:
    documented = raised(CALLERS[caller])
    expected = {
        error
        for error in raised(renewal.renew)
        if error.__name__ not in NOT_RAISED.get(caller, set())
    }

    missing = {
        error.__name__
        for error in expected
        if not any(issubclass(listed, error) for listed in documented)
    }
    assert not missing, f"{caller}'s Raises section omits {sorted(missing)}"
