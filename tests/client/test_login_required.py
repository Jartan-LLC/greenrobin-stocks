"""The interim login guard: a guarded function runs only after a login."""

import pytest

import greenrobin_stocks.globals as interim

pytestmark = pytest.mark.unit


def test_login_required_raises_when_logged_out():
    @interim.login_required
    def protected() -> str:
        return "ran"

    with pytest.raises(Exception, match="protected can only be called when logged in"):
        protected()


def test_login_required_calls_through_when_logged_in(logged_in: None):
    @interim.login_required
    def protected(value: str) -> str:
        return value

    assert protected("ran") == "ran"
