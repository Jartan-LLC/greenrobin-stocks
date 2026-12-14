"""A refused-then-answered token reply for the final-gate tests that run the refresh check."""

from greenrobin_stocks._accounts._records.urls import USER
from greenrobin_stocks._sessions import wire
from tests.conftest import HttpMock
from tests.integration.final_gate_offline import FinalGateRefusal

USER_ID = "0f000001-0000-4000-8000-0000000000f1"
PROFILE = {"id": USER_ID, "username": "planted-user-qx"}


def answer_refused_then(http: HttpMock, *, refresh: object, read: object = PROFILE) -> None:
    """Answer the profile read 401, the refresh with ``refresh``, the resent read with ``read``."""
    http.get(USER, status=401, json={"detail": "planted refusal"})
    if isinstance(refresh, FinalGateRefusal):
        http.post(wire.TOKEN_URL, status=refresh.status, json=refresh.body)
    else:
        http.post(wire.TOKEN_URL, json=refresh)
    http.get(USER, json=read)
