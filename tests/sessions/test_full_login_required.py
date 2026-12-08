"""``FullLoginRequiredError``: exported, on the base, named per N-6, the class both clients raise.

The reference page and the whole-surface test read ``__all__`` at run time, so ``make check``
covers the export's page entry and its convention; these cases pin the export itself, its
message, and that a renewal on either client raises the exported class.
"""

import pickle

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, GreenrobinStocksError
from greenrobin_stocks._sessions import errors
from greenrobin_stocks._sessions.errors import _FULL_LOGIN_MESSAGE
from greenrobin_stocks._sessions.renewal import renew
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import GuardedClient
from tests.sessions.support import PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN

pytestmark = pytest.mark.unit


@pytest.fixture
def harness_clients() -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(store_session=False)


def test_the_exception_is_exported_on_the_base_and_named_per_n_6() -> None:
    assert "FullLoginRequiredError" in greenrobin_stocks.__all__
    exported = greenrobin_stocks.FullLoginRequiredError
    assert exported is errors.FullLoginRequiredError
    assert issubclass(exported, GreenrobinStocksError)
    assert exported.__name__.endswith("Error")


def test_its_message_says_a_full_login_is_needed_and_may_need_app_approval() -> None:
    message = str(greenrobin_stocks.FullLoginRequiredError())

    assert message == _FULL_LOGIN_MESSAGE
    assert "can't be renewed" in message
    assert "full login" in message
    assert "login()" in message
    assert "approval in the Robinhood app" in message


def test_it_takes_no_message() -> None:
    with pytest.raises(TypeError):
        greenrobin_stocks.FullLoginRequiredError("another message")  # pyright: ignore[reportCallIssue] -- the refused argument is the test


def test_it_pickles_with_its_fixed_message() -> None:
    error = greenrobin_stocks.FullLoginRequiredError()

    rebuilt = pickle.loads(pickle.dumps(error))  # noqa: S301 -- loads only what it dumped

    assert type(rebuilt) is greenrobin_stocks.FullLoginRequiredError
    assert rebuilt.args == (_FULL_LOGIN_MESSAGE,)


def test_its_docstring_says_when_it_is_raised_and_names_retry_later_for_429_and_503() -> None:
    doc = greenrobin_stocks.FullLoginRequiredError.__doc__ or ""
    for words in ("device token", "dead", "login()", "RetryLaterError", "429", "503"):
        assert words in doc


def test_both_clients_raise_the_exported_class_with_the_fixed_message(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    # GIVEN a session with no device token, which can't be refreshed
    logged_out_client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN, refresh_token=PLANTED_REFRESH_TOKEN
    )
    current = logged_out_client._state.get(SessionState).current
    assert current is not None

    with pytest.raises(greenrobin_stocks.FullLoginRequiredError) as excinfo:
        support.run_on(logged_out_client, lambda state: renew(state, current.record, "test"))

    assert type(excinfo.value) is greenrobin_stocks.FullLoginRequiredError
    assert str(excinfo.value) == _FULL_LOGIN_MESSAGE
    assert excinfo.value.args == (_FULL_LOGIN_MESSAGE,)
    assert http.calls == []
