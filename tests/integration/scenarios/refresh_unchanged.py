"""A refresh that keeps the refresh token: the answer holds a new access token and token A.

As ``refresh_rotates`` otherwise, its ``pytest_configure`` included, so the refresh case
renews, and must report that the pair didn't rotate.
"""

from typing import Final

from greenrobin_stocks._sessions import wire
from tests.conftest import HttpMock
from tests.integration.scenarios.refresh_rotates import (
    REFRESH_TOKEN_A,
    SHARED_PLANTED,
    accept_check_and_answer_user,
    token_answer,
)
from tests.integration.scenarios.refresh_rotates import (
    pytest_configure as pytest_configure,  # noqa: PLC0414 -- the plugin's hook, re-exported
)

ACCESS_TOKEN_C: Final = "acc-Gu1Ys"  # noqa: S105 -- synthetic
PLANTED: Final = (*SHARED_PLANTED, ACCESS_TOKEN_C)


def replies(http: HttpMock) -> None:
    """Accept the check, and answer the refresh with a new access token and refresh token A."""
    accept_check_and_answer_user(http)
    http.post(wire.TOKEN_URL, json=token_answer(ACCESS_TOKEN_C, REFRESH_TOKEN_A))
