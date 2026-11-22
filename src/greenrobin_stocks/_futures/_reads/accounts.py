"""The Ceres accounts both products share: the login's entry for a product, and its URLs.

One accounts list holds a login's futures and event-contract accounts alike. Nothing here
sends a request.
"""

from collections.abc import Iterable

from greenrobin_stocks._futures._reads.errors import ACCOUNT_NOUNS, Product
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError

# The base of every futures and event-contract account and order request.
CERES_URL = "https://api.robinhood.com/ceres/v1/"
ACCOUNTS_URL = f"{CERES_URL}accounts/"


def product_account(entries: Iterable[JSONValue], *, account_type: str) -> JSONValue:
    """Return the login's account of a product: the first entry of ``account_type``.

    The first entry of the type, in Robinhood's order, is taken: whether a login can hold more
    than one account of a product is not known.

    Args:
        entries: Every page's entries of the accounts list.
        account_type: The ``accountType`` marking the product's account, compared exactly.

    Returns:
        The entry, or ``None`` when no entry has the type.

    Raises:
        UnexpectedResponseError: An entry read before the one found isn't an object.
    """
    for entry in entries:
        if not isinstance(entry, dict):
            raise UnexpectedResponseError(
                method="GET", url=ACCOUNTS_URL, body=entry, detail="an account is not an object"
            )
        if entry.get("accountType") == account_type:
            return entry
    return None


def usable_account_id(account_id: str | None, *, product: Product) -> str:
    """Return a resolved account's id, as a URL path or a request body takes it.

    The account models read ``id`` as a hyphenated UUID, so an id that is present holds
    nothing that would change the URL or the body.

    Raises:
        UnexpectedResponseError: The account has no id; nothing further is sent.
    """
    if account_id is None:
        detail = f"the {ACCOUNT_NOUNS[product]} has no id"
        raise UnexpectedResponseError(method="GET", url=ACCOUNTS_URL, detail=detail)
    return account_id


def account_url(account_id: str | None, tail: str, *, product: Product) -> str:
    """Return the URL ``tail`` names under an account; an unusable id raises, sending nothing.

    Raises:
        UnexpectedResponseError: As ``usable_account_id`` raises it.
    """
    return f"{ACCOUNTS_URL}{usable_account_id(account_id, product=product)}/{tail}"
