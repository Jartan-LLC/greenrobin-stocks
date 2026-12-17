"""The futures product's request base: its name, its header and the login's account.

Every futures request carries ``Rh-Contract-Protected: true``. The reads and the cancel send
through the entry points here, which attach ``HEADERS``, so the header is bound in this
module alone. Event-contract requests carry no such header and don't go through here.
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._reads.accounts import ACCOUNTS_URL, product_account
from greenrobin_stocks._futures._reads.errors import Product
from greenrobin_stocks._futures._reads.futures_models import FuturesAccount
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue, paginate, request
from greenrobin_stocks._request.entries import Answer, exchange
from greenrobin_stocks._request.values import QueryParams

PRODUCT: Product = "futures"
HEADERS: Final[Mapping[str, str]] = MappingProxyType({"Rh-Contract-Protected": "true"})


def futures_get(
    state: ClientState, url: str, *, params: QueryParams | None = None
) -> Routine[JSONValue | None]:
    """Send one futures GET, with the futures header, and return its decoded answer.

    Raises:
        RequestFailedError: As ``request`` raises it.
    """
    return (yield from request(state, "GET", url, params=params, headers=HEADERS))


def futures_pages(
    state: ClientState,
    url: str,
    *,
    params: QueryParams | None = None,
    cursor_param: str | None = None,
) -> Routine[list[JSONValue]]:
    """Read every page from ``url``, each request with the futures header.

    Raises:
        RequestFailedError: As ``paginate`` raises it.
    """
    return (
        yield from paginate(state, url, params=params, headers=HEADERS, cursor_param=cursor_param)
    )


def futures_post(state: ClientState, url: str, *, json: JSONValue) -> Routine[Answer]:
    """Send one futures POST with a JSON body and the futures header, resent only after a 401.

    Raises:
        RequestFailedError: As ``exchange`` raises it.
    """
    return (
        yield from exchange(
            state, "POST", url, params=None, json=json, data=None, hooked=True, headers=HEADERS
        )
    )


def resolve_futures_account(state: ClientState) -> Routine[FuturesAccount | None]:
    """Resolve the login's futures account.

    It reads every page of the Ceres accounts list. The one ``FUTURES`` entry is the login's.
    ``None`` when there is no such entry: an empty list, or one without it, is how Robinhood
    answers a login without a futures account.

    Raises:
        UnexpectedResponseError: A page or an entry can't be read; also as ``paginate``
            raises it.
        MultipleProductAccountsError: The list holds more than one ``FUTURES`` entry.
        UnreadableFieldError: The ``FUTURES`` entry holds a value a field can't read.
    """
    entries = yield from futures_pages(state, ACCOUNTS_URL)
    entry = product_account(entries, product=PRODUCT)
    return None if entry is None else build(FuturesAccount, entry)
