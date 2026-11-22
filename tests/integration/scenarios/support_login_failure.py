"""A login that fails for another reason: the stored session's check is answered 500.

The run logs in through the real live login, whose failure must stop the run before its one
case with the login's failure line, not the setup message.
"""

from typing import Final

from greenrobin_stocks import Client
from greenrobin_stocks._sessions import wire
from greenrobin_stocks._sessions.state import SessionRecord
from tests.conftest import HttpMock
from tests.integration.offline import stored_session_client
from tests.integration.registry import CaseContext, ReadCase, Registry

PLANTED_ACCESS_TOKEN: Final = "acc-Sq7Bv"  # noqa: S105 -- synthetic
PLANTED_REFRESH_TOKEN: Final = "ref-Ew3Kn"  # noqa: S105 -- synthetic
PLANTED_DEVICE_TOKEN: Final = "dev-Ih5Up"  # noqa: S105 -- synthetic
PLANTED_BODY: Final = "body-Nx9Ga"
PLANTED: Final = (PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN, PLANTED_DEVICE_TOKEN, PLANTED_BODY)

CASE_METHOD: Final = "get_login_failure_case"


def _call(_context: CaseContext) -> list[str]:
    return []


REGISTRY: Final = Registry((ReadCase(CASE_METHOD, _call),), ())


def replies(http: HttpMock) -> None:
    """Answer the stored session's check 500, with a planted body."""
    http.get(wire.CHECK_URL, status=500, json={"detail": PLANTED_BODY})


def client_source(http: HttpMock) -> Client:
    """Log in through the live login from a stored file holding planted tokens."""
    return stored_session_client(
        http,
        SessionRecord(
            token_type="Bearer",  # noqa: S106 -- a token type
            access_token=PLANTED_ACCESS_TOKEN,
            refresh_token=PLANTED_REFRESH_TOKEN,
            device_token=PLANTED_DEVICE_TOKEN,
            issued_at=1_699_999_000.0,
            expires_in=86400,
            scope="internal",
            username=None,
        ),
    )
