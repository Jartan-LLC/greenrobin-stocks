"""Read cases and never-call entries of the sessions area."""

from tests.integration.registry import Kind, NeverCall, ReadCase

CASES = (ReadCase("get_login_state", lambda ctx: ctx.client.get_login_state()),)

NEVER_CALL = (
    NeverCall("login", Kind.SESSION),
    NeverCall("login_with_tokens", Kind.SESSION),
    NeverCall("logout", Kind.SESSION),
    NeverCall("refresh_token", Kind.SESSION),
)
