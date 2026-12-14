"""The Ceres accounts both products share: the login's entry for a product, and its URLs.

One accounts list holds a login's futures and event-contract accounts alike. Nothing here
sends a request.
"""

from collections.abc import Iterable

from greenrobin_stocks._accounts import ACCOUNT_NOUNS, MultipleProductAccountsError
from greenrobin_stocks._futures._reads.errors import Product
from greenrobin_stocks._request import IncompleteResponseError, JSONValue, UnexpectedResponseError

# The base of every futures and event-contract account and order request.
CERES_URL = "https://api.robinhood.com/ceres/v1/"
ACCOUNTS_URL = f"{CERES_URL}accounts/"

# The ``accountType`` marking each product's entry in the accounts list.
_ACCOUNT_TYPES: dict[Product, str] = {"futures": "FUTURES", "event contracts": "SWAP"}


def product_account(entries: Iterable[JSONValue], *, product: Product) -> JSONValue:
    """Return the login's one account of a product: the entry of its ``accountType``.

    Every entry is read, so a login listing more than one account of the product raises,
    rather than one being picked.

    Args:
        entries: Every page's entries of the accounts list.
        product: The product, whose ``accountType`` in ``_ACCOUNT_TYPES`` is compared
            exactly; the exception names it.

    Returns:
        The entry, or ``None`` when no entry has the type.

    Raises:
        UnexpectedResponseError: An entry isn't an object.
        MultipleProductAccountsError: More than one entry has the type.
    """
    account_type = _ACCOUNT_TYPES[product]
    found: list[JSONValue] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise UnexpectedResponseError(
                method="GET", url=ACCOUNTS_URL, body=entry, detail="an account is not an object"
            )
        if entry.get("accountType") == account_type:
            found.append(entry)
    if len(found) > 1:
        raise MultipleProductAccountsError(product=product, listed=len(found))
    return found[0] if found else None


def required_account_id(account_id: str | None, *, product: Product) -> str:
    """Return a resolved account's id, as a URL path or a request body takes it.

    The account models read ``id`` as a hyphenated UUID, so an id that is present holds
    nothing that would change the URL or the body.

    Raises:
        IncompleteResponseError: The account has no id; nothing further is sent.
    """
    if account_id is None:
        raise IncompleteResponseError("id", subject=ACCOUNT_NOUNS[product])
    return account_id


def account_url(account_id: str | None, tail: str, *, product: Product) -> str:
    """Return the URL ``tail`` names under an account; an unusable id raises, sending nothing.

    Raises:
        IncompleteResponseError: As ``required_account_id`` raises it.
    """
    return f"{ACCOUNTS_URL}{required_account_id(account_id, product=product)}/{tail}"
