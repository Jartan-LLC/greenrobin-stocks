"""The signed mode's types: what a signer receives, what it returns, and where signed pages go.

A routine of the official Crypto Trading API passes ``signer=`` to ``request`` or
``paginate``. The request path then builds each send without the session's
``Authorization``, calls no session hook, follows no redirect, and calls the signer once per
send, retries included, adding the headers it returns to that send only.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TypeAlias

# The only host a signed read's ``next`` link is followed to, over https on its default port.
SIGNED_PAGE_HOST = "trading.robinhood.com"


@dataclass(frozen=True)
class SigningInput:
    """One send of a signed request, as the request path built it, for the signer to sign.

    Attributes:
        method: The upper-case HTTP method, such as ``"GET"``.
        path: The path with its query string as the request's URL carries it on the wire,
            percent-encoding included: a leading slash, no scheme or host, ``?`` and the
            query when there is one, such as ``"/api/v1/crypto/trading/holdings/?limit=2"``.
        body: The body bytes this send carries, ``b""`` when there is none. A JSON body is
            serialized once, when the request is built, and these are the bytes that go out.
        now: The client's clock (``ClientState.clock.now()``), in seconds since the epoch,
            read as this send is built: the time the signer stamps. The test harness's
            ``FakeClock`` fixes it.
    """

    method: str
    path: str
    body: bytes
    now: float


Signer: TypeAlias = Callable[[SigningInput], Mapping[str, str]]
"""Return the headers to add to one send, such as ``x-api-key``, ``x-timestamp`` and
``x-signature``; called before each send, so they go on that send only."""
