"""The endpoints and request bodies the login sends, as 3.4.16 sends them.

A login from a stored session checks its token with one read. A full login posts its
credentials to the token endpoint, where a refresh also posts, with the same client id.
Robinhood answers a login that needs verification with a workflow; these are the requests that
carry it through: start the workflow's machine, read its challenge, poll an app approval,
switch to SMS, answer a code, and tell the workflow to continue.
"""

from dataclasses import dataclass, field
from typing import Final

from greenrobin_stocks._request import JSONValue

API: Final = "https://api.robinhood.com"

# The OAuth token endpoint a login posts its credentials to and a refresh its refresh token.
TOKEN_URL: Final = f"{API}/oauth2/token/"
# Robinhood's web client's id, sent with every full login and refresh, and its CAPTCHA site
# key, sent with every full login.
CLIENT_ID: Final = "c82SH0WZOsabOXGP2sxqcj34FxkvfnWRZBKlBjFS"
GR_KEY: Final = "6Leq-w4qAAAAAEAT7gwYSJ21_sYIejmG73oR3fAO"

# The read a stored session's login sends to check its token, as 3.4.16 checks it.
CHECK_URL: Final = f"{API}/positions/"
CHECK_PARAMS: Final = {"nonzero": "true"}

MACHINE_URL: Final = f"{API}/pathfinder/user_machine/"

# Sent to the inquiries URL: switch an app-approval challenge to SMS.
FALLBACK_BODY: Final[JSONValue] = {"sequence": 0, "user_input": {"status": "fallback"}}
# Sent once to the inquiries URL after a validated SMS code.
FINALIZE_BODY: Final[JSONValue] = {"sequence": 1, "user_input": {"status": "continue"}}
# Sent to the inquiries URL until the workflow reads approved.
COMPLETION_BODY: Final[JSONValue] = {"sequence": 0, "user_input": {"status": "continue"}}


def machine_body(device_token: str, workflow_id: str) -> JSONValue:
    """Return the body that starts the verification workflow's machine.

    >>> machine_body("dev-1", "wf-1")
    {'device_id': 'dev-1', 'flow': 'suv', 'input': {'workflow_id': 'wf-1'}}
    """
    return {"device_id": device_token, "flow": "suv", "input": {"workflow_id": workflow_id}}


def inquiries_url(machine_id: str) -> str:
    """Return the URL that reads, switches and continues the machine's workflow.

    >>> inquiries_url("m-1")
    'https://api.robinhood.com/pathfinder/inquiries/m-1/user_view/'
    """
    return f"{API}/pathfinder/inquiries/{machine_id}/user_view/"


def prompt_status_url(challenge_id: str) -> str:
    """Return the URL that reads an app-approval challenge's status.

    >>> prompt_status_url("c-1")
    'https://api.robinhood.com/push/c-1/get_prompts_status/'
    """
    return f"{API}/push/{challenge_id}/get_prompts_status/"


def challenge_respond_url(challenge_id: str) -> str:
    """Return the URL an SMS or email code is answered at.

    >>> challenge_respond_url("c-1")
    'https://api.robinhood.com/challenge/c-1/respond/'
    """
    return f"{API}/challenge/{challenge_id}/respond/"


def code_body(code: str) -> JSONValue:
    """Return the body that answers a challenge with ``code``.

    >>> code_body("123456")
    {'response': '123456'}
    """
    return {"response": code}


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginRequest:
    """The values one login sends to the token endpoint, every re-login of it included.

    Attributes:
        username: The Robinhood username.
        password: The Robinhood password.
        device_token: The device token the tokens are issued to.
        request_id: The id of this login, the same on its re-logins.
        expires_in: The token lifetime asked for, in seconds.
        scope: The token scope asked for.
        gr_token: A CAPTCHA token, or ``None`` for none.
        force_sms: Whether to ask for the verification by SMS.
    """

    # The username is kept out of the repr as the tokens are: it is half of the credentials.
    username: str = field(repr=False)
    password: str = field(repr=False)
    device_token: str = field(repr=False)
    request_id: str
    expires_in: int
    scope: str
    gr_token: str | None = field(repr=False)
    force_sms: bool

    def body(self) -> JSONValue:
        """Return the login's JSON body, as 3.4.16 sends it, with no ``mfa_code``.

        >>> body = LoginRequest(username="u", password="p", device_token="d", request_id="r",
        ...     expires_in=60, scope="internal", gr_token=None, force_sms=True).body()
        >>> body["grant_type"], body["challenge_type"], "gr_token" in body
        ('password', 'sms', False)
        """
        body: dict[str, JSONValue] = {
            "device_token": self.device_token,
            "client_id": CLIENT_ID,
            "create_read_only_secondary_token": True,
            "expires_in": self.expires_in,
            "grant_type": "password",
            "scope": self.scope,
            "token_request_path": "/login/",
            "username": self.username,
            "password": self.password,
            "try_passkeys": False,
            "request_id": self.request_id,
            "gr_key": GR_KEY,
        }
        if self.gr_token:
            body["gr_token"] = self.gr_token
        if self.force_sms:
            body["challenge_type"] = "sms"
        return body
