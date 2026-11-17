"""The endpoints and request bodies the login sends, as 3.4.16 sends them.

Robinhood answers a login that needs verification with a workflow; these are the requests
that carry it through: start the workflow's machine, read its challenge, poll an app
approval, switch to SMS, answer a code, and tell the workflow to continue.
"""

from typing import Final

from greenrobin_stocks._request import JSONValue

API: Final = "https://api.robinhood.com"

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
