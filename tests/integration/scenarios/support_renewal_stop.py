"""A session that can't be renewed mid-run: the second case raises ``FullLoginRequiredError``.

The run logs in once through the real live login on an accepted stored file. Its first case
passes; its second raises ``FullLoginRequiredError`` caused by a planted refusal, which must
stop the run with the setup message before the third case.
"""

from typing import Final, NoReturn

from greenrobin_stocks import Client, FullLoginRequiredError, RequestRefusedError
from greenrobin_stocks._sessions import wire
from greenrobin_stocks._sessions.state import SessionRecord
from tests.conftest import HttpMock
from tests.integration.offline import stored_session_client
from tests.integration.registry import CaseContext, ReadCase, Registry

PLANTED_ACCESS_TOKEN: Final = "acc-Ve5Gs"  # noqa: S105 -- synthetic
PLANTED_REFRESH_TOKEN: Final = "ref-Lp9Nw"  # noqa: S105 -- synthetic
PLANTED_DEVICE_TOKEN: Final = "dev-Ob4Tx"  # noqa: S105 -- synthetic
PLANTED_ITEM: Final = "item-Yk1Fm"
PLANTED_BODY: Final = "body-Cu6Rh"
PLANTED_MESSAGE: Final = "msg-Ji2Dz"
PLANTED: Final = (
    PLANTED_ACCESS_TOKEN,
    PLANTED_REFRESH_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_ITEM,
    PLANTED_BODY,
    PLANTED_MESSAGE,
)

FIRST_METHOD: Final = "get_renewal_first"
REFUSED_METHOD: Final = "get_renewal_refused"
AFTER_METHOD: Final = "get_renewal_after"


def _first(_context: CaseContext) -> list[str]:
    return [PLANTED_ITEM]


def _refused(_context: CaseContext) -> NoReturn:
    cause = RequestRefusedError(
        method="POST",
        url=wire.TOKEN_URL,
        status=400,
        body={"error": PLANTED_BODY},
        detail=PLANTED_MESSAGE,
    )
    raise FullLoginRequiredError(PLANTED_MESSAGE) from cause


def _after(_context: CaseContext) -> list[str]:
    return [PLANTED_ITEM]


REGISTRY: Final = Registry(
    (
        ReadCase(FIRST_METHOD, _first),
        ReadCase(REFUSED_METHOD, _refused),
        ReadCase(AFTER_METHOD, _after),
    ),
    (),
)


def replies(http: HttpMock) -> None:
    """Accept the stored session's check."""
    http.get(wire.CHECK_URL, query=wire.CHECK_PARAMS, json={"next": None, "results": []})


def client_source(http: HttpMock) -> Client:
    """Log in through the live login from an accepted stored file holding planted tokens."""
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
