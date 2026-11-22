"""A refresh that rotates the pair: the refresh case renews the stored session to pair B.

The run logs in through the real live login on a stored file holding pair A, which isn't
stale by the clock. Robinhood's token endpoint answers the first refresh with pair B and
refuses any later one, as it refuses a refresh token already used. Loaded with ``-p`` too, so
its ``pytest_configure`` sets the run's client source after the offline plugin's.
"""

import dataclasses
from typing import Final

import pytest

from greenrobin_stocks._accounts._records.urls import USER
from greenrobin_stocks._sessions import wire
from greenrobin_stocks._sessions.state import SessionRecord
from tests.conftest import HttpMock
from tests.integration.live_run import RUN_CONFIG
from tests.integration.offline import OFFLINE_HTTP, stored_session_client

ACCESS_TOKEN_A: Final = "acc-Wr3Nb"  # noqa: S105 -- synthetic
REFRESH_TOKEN_A: Final = "ref-Hq8Js"  # noqa: S105 -- synthetic
ACCESS_TOKEN_B: Final = "acc-Tm5Ku"  # noqa: S105 -- synthetic
REFRESH_TOKEN_B: Final = "ref-Ex2Pg"  # noqa: S105 -- synthetic
DEVICE_TOKEN: Final = "dev-Ly6Vo"  # noqa: S105 -- synthetic
USERNAME: Final = "user-Fc9Ra"
EMAIL: Final = "mail-Zi4Dq@example.com"
REUSED_BODY: Final = "body-Ka7Mw"
SHARED_PLANTED: Final = (DEVICE_TOKEN, USERNAME, EMAIL, ACCESS_TOKEN_A, REFRESH_TOKEN_A)
PLANTED: Final = (*SHARED_PLANTED, ACCESS_TOKEN_B, REFRESH_TOKEN_B, REUSED_BODY)

RECORD: Final = SessionRecord(
    token_type="Bearer",  # noqa: S106 -- a token type
    access_token=ACCESS_TOKEN_A,
    refresh_token=REFRESH_TOKEN_A,
    device_token=DEVICE_TOKEN,
    issued_at=1_700_000_000.0,
    expires_in=86400,
    scope="internal",
    username=None,
)


def token_answer(access_token: str, refresh_token: str) -> dict[str, object]:
    """A token endpoint's answer to a refresh, holding the given pair."""
    return {
        "token_type": "Bearer",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_in": 86400,
        "scope": "internal",
    }


def accept_check_and_answer_user(http: HttpMock) -> None:
    """Accept the stored session's check, and answer the user read with planted fields."""
    http.get(wire.CHECK_URL, query=wire.CHECK_PARAMS, json={"next": None, "results": []})
    http.get(USER, json={"username": USERNAME, "email": EMAIL})


def replies(http: HttpMock) -> None:
    """Accept the check, rotate the pair on the first refresh, refuse any later one."""
    accept_check_and_answer_user(http)
    http.post(wire.TOKEN_URL, json=token_answer(ACCESS_TOKEN_B, REFRESH_TOKEN_B))
    http.post(wire.TOKEN_URL, status=400, json={"error": REUSED_BODY})


def pytest_configure(config: pytest.Config) -> None:
    """Log the run in through the live login from a stored file holding pair A."""
    http = config.stash[OFFLINE_HTTP]
    config.stash[RUN_CONFIG] = dataclasses.replace(
        config.stash[RUN_CONFIG], client_source=lambda: stored_session_client(http, RECORD)
    )
