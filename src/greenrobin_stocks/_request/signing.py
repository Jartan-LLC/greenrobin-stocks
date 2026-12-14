"""The signed mode: its value, what a signer receives and returns, and where signed pages go.

A routine of the official Crypto Trading API passes a ``SignedMode`` as ``signed=`` to
``exchange`` or ``paginate``. The request path then, for that request only:

- builds each send without ``Authorization``, neither the session's nor one the httpx2
  client adds as a default header, and sends it with the httpx2 client's own ``auth`` off;
- builds each send without ``Cookie``, whatever the httpx2 client's cookie jar or default
  headers hold. An answer's ``Set-Cookie`` still goes into that jar, as httpx2 stores
  every answer's cookies, so a later unsigned request to a host the cookie matches carries
  it; the jar isn't saved to the session file;
- calls no session hook, so a 401 is final and not resent;
- sends with redirects off, so a redirect is refused with its 3XX status and no hop is sent;
- calls the signer once per send, retries and pages included, adding the headers it
  returns to that send only;
- follows a paged read's ``next`` link only to a URL ``is_robinhood_url`` accepts on the
  mode's host, whose path starts with the mode's prefix, with no ``.`` or ``..`` segment and
  no userinfo.

Everything else is as for any request: the bound, the GET retry on 429 and 503, no POST
resend, the ``User-Agent``, and the other package headers (``_core/headers.py``), the app's
``Origin``, ``Referer`` and ``X-Robinhood-API-Version`` included.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TypeAlias

# The official API's host, the only one a signed read's ``next`` link is followed to.
SIGNED_PAGE_HOST = "trading.robinhood.com"
# The path prefix of every official API operation, and of every signed ``next`` link followed.
SIGNED_PATH_PREFIX = "/api/"


@dataclass(frozen=True)
class SigningInput:
    """One send of a signed request, as the request path built it, for the signer to sign.

    Attributes:
        method: The upper-case HTTP method, such as ``"GET"``.
        path: The path with its query string as the request's URL carries it on the wire,
            percent-encoding included: a leading slash, no scheme or host, ``?`` and the
            query when there is one, such as
            ``"/api/v1/crypto/trading/trading_pairs/?symbol=BTC-USD"``.
        body: The body bytes this send carries, ``b""`` when there is none. A JSON body is
            serialized once, when the request is built, and these are the bytes that go out.
        now: The client's clock (``ClientState.clock.now()``), in seconds since the epoch,
            read as this send is built: the time the signer stamps.
    """

    method: str
    path: str
    body: bytes
    now: float


Signer: TypeAlias = Callable[[SigningInput], Mapping[str, str]]
"""Return the headers to add to one send, such as ``x-api-key``, ``x-timestamp`` and
``x-signature``; called before each send, so they go on that send only."""


@dataclass(frozen=True)
class SignedMode:
    """The signed mode of one request or paged read, as a routine passes it to the path.

    Attributes:
        signer: Signs each send.
        host: The only host a ``next`` link of a paged read is followed to.
        path_prefix: The prefix the path of a followed ``next`` link starts with, as httpx2
            normalizes it.
    """

    signer: Signer
    host: str
    path_prefix: str
