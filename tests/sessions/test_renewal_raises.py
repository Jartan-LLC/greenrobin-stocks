"""``renew``'s ``Raises:`` section is the one list of a renewal's failures.

The public twins a renewal's failure reaches, ``refresh_token`` and ``login`` on both clients,
write the list out in full, so a failure added to ``renew`` without them fails here. A twin may
name a subclass in place of the class ``renew`` names, as ``refresh_token`` names the request
path's two never-connected failures. A login whose stored session can't be renewed goes on to
a full login, so it raises no ``FullLoginRequiredError``.

The internal routines a renewal's failure passes through point to ``renew``'s section instead
of copying it, and state only what they add or drop.
"""

import inspect
from collections.abc import Callable

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._sessions import login, refresh, renewal
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

PUBLIC_TWINS: dict[str, Callable[..., object]] = {
    "Client.refresh_token": Client.refresh_token,
    "AsyncClient.refresh_token": AsyncClient.refresh_token,
    "Client.login": Client.login,
    "AsyncClient.login": AsyncClient.login,
}
NOT_RAISED = {
    "Client.login": {"FullLoginRequiredError"},
    "AsyncClient.login": {"FullLoginRequiredError"},
}
INTERNAL_ROUTINES: dict[str, Callable[..., object]] = {
    "renewal.before_request": renewal.before_request,
    "renewal.after_unauthorized": renewal.after_unauthorized,
    "renewal.renew_then_again": renewal.renew_then_again,
    "refresh.refresh_session": refresh.refresh_session,
    "login.run_login": login.run_login,
}
POINTER = "``renew``'s ``Raises:`` section is the list"


def test_the_reference_list_is_read_from_renew() -> None:
    reference = raised(renewal.renew)

    assert len(reference) >= 2
    assert all(issubclass(error, BaseException) for error in reference)


@pytest.mark.parametrize("twin", sorted(PUBLIC_TWINS))
def test_each_public_twin_documents_every_failure_renew_raises(twin: str) -> None:
    documented = raised(PUBLIC_TWINS[twin])
    expected = {
        error
        for error in raised(renewal.renew)
        if error.__name__ not in NOT_RAISED.get(twin, set())
    }

    missing = {
        error.__name__
        for error in expected
        if not any(issubclass(listed, error) for listed in documented)
    }
    assert not missing, f"{twin}'s Raises section omits {sorted(missing)}"


@pytest.mark.parametrize("routine", sorted(INTERNAL_ROUTINES))
def test_each_internal_routine_points_to_renew_s_raises_section(routine: str) -> None:
    docstring = " ".join((inspect.getdoc(INTERNAL_ROUTINES[routine]) or "").split())

    assert POINTER in docstring, f"{routine}'s docstring doesn't point to renew's Raises"


def test_renew_itself_holds_the_list_rather_than_a_pointer() -> None:
    docstring = " ".join((inspect.getdoc(renewal.renew) or "").split())

    assert POINTER not in docstring
