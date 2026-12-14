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

# Each name is re-exported with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from greenrobin_stocks._accounts._selection.errors import ACCOUNT_NOUNS as ACCOUNT_NOUNS
from greenrobin_stocks._accounts._selection.errors import (
    DefaultAccountError as DefaultAccountError,
)
from greenrobin_stocks._accounts._selection.errors import (
    MultipleProductAccountsError as MultipleProductAccountsError,
)
from greenrobin_stocks._accounts._selection.methods import AsyncMethods as AsyncMethods
from greenrobin_stocks._accounts._selection.methods import SyncMethods as SyncMethods
from greenrobin_stocks._accounts._selection.models import Account as Account
from greenrobin_stocks._accounts._selection.models import (
    AccountCashBalance as AccountCashBalance,
)
from greenrobin_stocks._accounts._selection.models import (
    AccountMarginBalance as AccountMarginBalance,
)
from greenrobin_stocks._accounts._selection.models import Portfolio as Portfolio
from greenrobin_stocks._accounts._selection.operations import choose_account as choose_account
from greenrobin_stocks._accounts._selection.operations import (
    choose_account_with_listing as choose_account_with_listing,
)
from greenrobin_stocks._accounts._selection.operations import (
    list_account_entries as list_account_entries,
)
from greenrobin_stocks._accounts._selection.operations import list_accounts as list_accounts
from greenrobin_stocks._accounts._selection.operations import (
    listed_account_entry as listed_account_entry,
)
from greenrobin_stocks._accounts._selection.operations import (
    listed_account_number as listed_account_number,
)
from greenrobin_stocks._accounts._selection.operations import (
    read_accounts_asked as read_accounts_asked,
)
from greenrobin_stocks._accounts._selection.operations import read_portfolio as read_portfolio
from greenrobin_stocks._accounts._selection.operations import (
    resolve_account as resolve_account,
)
from greenrobin_stocks._accounts._selection.rules import AccountsAsked as AccountsAsked
from greenrobin_stocks._accounts._selection.rules import (
    account_number_of as account_number_of,
)
from greenrobin_stocks._accounts._selection.rules import account_of_read as account_of_read
from greenrobin_stocks._accounts._selection.rules import account_url as account_url
from greenrobin_stocks._accounts._selection.rules import (
    account_url_number as account_url_number,
)
from greenrobin_stocks._accounts._selection.rules import (
    account_url_segment as account_url_segment,
)
from greenrobin_stocks._accounts._selection.rules import (
    asked_account_number as asked_account_number,
)
from greenrobin_stocks._accounts._selection.rules import (
    check_account_number as check_account_number,
)
from greenrobin_stocks._accounts._selection.rules import (
    checked_account_numbers as checked_account_numbers,
)
from greenrobin_stocks._accounts._selection.rules import default_entry as default_entry
from greenrobin_stocks._accounts._selection.rules import entry_field as entry_field
from greenrobin_stocks._accounts._selection.rules import entry_number as entry_number
from greenrobin_stocks._accounts._selection.rules import listed_entries as listed_entries
from greenrobin_stocks._accounts._selection.rules import (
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
