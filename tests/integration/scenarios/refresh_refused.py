"""A refresh the token endpoint refuses: the refresh case must stop the run.

As ``refresh_rotates`` otherwise, its ``pytest_configure`` included. The refusal carries a
planted body, and nothing may be sent after it.
"""

from typing import Final

from greenrobin_stocks._sessions import wire
from tests.conftest import HttpMock
from tests.integration.scenarios.refresh_rotates import (
    SHARED_PLANTED,
    accept_check_and_answer_user,
)
from tests.integration.scenarios.refresh_rotates import (
    pytest_configure as pytest_configure,  # noqa: PLC0414 -- the plugin's hook, re-exported
)

REFUSED_BODY: Final = "body-Ns5Xe"
PLANTED: Final = (*SHARED_PLANTED, REFUSED_BODY)


def replies(http: HttpMock) -> None:
    """Accept the check, and refuse the refresh with a planted body."""
    accept_check_and_answer_user(http)
    http.post(wire.TOKEN_URL, status=400, json={"error": REFUSED_BODY})
