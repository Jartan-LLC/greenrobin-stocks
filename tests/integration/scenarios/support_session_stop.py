"""A stored session that can't be renewed: its check and its refresh are both refused.

The run logs in through the real live login on a stored file holding planted tokens, so it
must stop before its one case with the setup message, after the check and the refresh.
"""

from typing import Final

from greenrobin_stocks import Client
from greenrobin_stocks._sessions import wire
from greenrobin_stocks._sessions.state import SessionRecord
from tests.conftest import HttpMock
from tests.integration.offline import stored_session_client
from tests.integration.registry import CaseContext, ReadCase, Registry

PLANTED_ACCESS_TOKEN: Final = "acc-Hn6Yd"  # noqa: S105 -- synthetic
PLANTED_REFRESH_TOKEN: Final = "ref-Mb3Ok"  # noqa: S105 -- synthetic
PLANTED_DEVICE_TOKEN: Final = "dev-Zt8Ci"  # noqa: S105 -- synthetic
PLANTED_CHECK_BODY: Final = "body-Pw2Le"
PLANTED_REFRESH_BODY: Final = "body-Qj7Ar"
PLANTED: Final = (
    PLANTED_ACCESS_TOKEN,
    PLANTED_REFRESH_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_CHECK_BODY,
    PLANTED_REFRESH_BODY,
)

CASE_METHOD: Final = "get_session_stop_case"


def _call(_context: CaseContext) -> list[str]:
    return []


REGISTRY: Final = Registry((ReadCase(CASE_METHOD, _call),), ())


def replies(http: HttpMock) -> None:
    """Refuse the stored session's check, then its refresh, with planted bodies."""
    http.get(wire.CHECK_URL, status=401, json={"detail": PLANTED_CHECK_BODY})
    http.post(wire.TOKEN_URL, status=400, json={"error": PLANTED_REFRESH_BODY})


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
