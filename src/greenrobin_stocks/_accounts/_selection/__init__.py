"""Account listing and the default account, and the selection other areas share.

This sub-package holds ``get_all_accounts``, ``load_account_profile`` and
``load_portfolio_profile`` on ``SyncMethods`` and ``AsyncMethods``, the ``Account``,
``AccountCashBalance``, ``AccountMarginBalance`` and ``Portfolio`` models, and
``DefaultAccountError`` and ``MultipleProductAccountsError``. It also holds,
package-private, the account-selection routines the other sub-packages and slots call, and
``ACCOUNT_NOUNS``, the name each product's account takes in a message.

``_records``, ``_holdings`` and ``_history`` import those routines from here; every other slot
imports the ones it calls from ``greenrobin_stocks._accounts``, which re-imports only those.
Only the classes in ``__all__`` are exported from the package.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from greenrobin_stocks._accounts._selection.errors import (
    ACCOUNT_NOUNS as ACCOUNT_NOUNS,
    DefaultAccountError as DefaultAccountError,
    MultipleProductAccountsError as MultipleProductAccountsError,
)
from greenrobin_stocks._accounts._selection.methods import (
    AsyncMethods as AsyncMethods,
    SyncMethods as SyncMethods,
)
from greenrobin_stocks._accounts._selection.models import (
    Account as Account,
    AccountCashBalance as AccountCashBalance,
    AccountMarginBalance as AccountMarginBalance,
    Portfolio as Portfolio,
)
from greenrobin_stocks._accounts._selection.operations import (
    ChosenAccount as ChosenAccount,
    choose_account as choose_account,
    list_account_entries as list_account_entries,
    list_accounts as list_accounts,
    listed_account_entry as listed_account_entry,
    listed_account_number as listed_account_number,
    read_accounts_asked as read_accounts_asked,
    read_chosen_account as read_chosen_account,
    read_portfolio as read_portfolio,
    resolve_account as resolve_account,
)
from greenrobin_stocks._accounts._selection.rules import (
    API as API,
    AccountsAsked as AccountsAsked,
    account_number_of as account_number_of,
    account_of_read as account_of_read,
    account_url as account_url,
    account_url_number as account_url_number,
    account_url_segment as account_url_segment,
    asked_account_number as asked_account_number,
    check_account_number as check_account_number,
    checked_account_numbers as checked_account_numbers,
    default_entry as default_entry,
    entry_number as entry_number,
    listed_entries as listed_entries,
    not_an_account_url as not_an_account_url,
)

# Ordered, not sorted: the models, then the exceptions.
__all__: list[str] = [  # noqa: RUF022
    "Account",
    "AccountCashBalance",
    "AccountMarginBalance",
    "Portfolio",
    "DefaultAccountError",
    "MultipleProductAccountsError",
]

CLIENT_DOC = ""
