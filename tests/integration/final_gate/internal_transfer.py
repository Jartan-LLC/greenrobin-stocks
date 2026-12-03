"""The final gate's $1 internal transfer: the second account it names, and its listing label.

The second account is the listing's default, when it isn't the gate account, is an
``individual`` account and isn't deactivated; otherwise the first other listed account that
passes the same check. Screens never show its number: they name it by its listing label,
``A<n>``, its place in ``get_all_accounts()``'s order counting from ``A0``.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from greenrobin_stocks import Account

INDIVIDUAL: Final = "individual"
DEFAULT_WHY: Final = "the listing's default"
OTHER_WHY: Final = "the first other individual account"
NO_SECOND_ACCOUNT: Final = "no second individual account"


@dataclass(frozen=True)
class SecondAccount:
    """The account the internal transfer sends to.

    Attributes:
        number: Its account number, sent but never shown.
        label: Its listing label, ``A<n>``.
        why: Why it was chosen: :data:`DEFAULT_WHY` or :data:`OTHER_WHY`.
    """

    number: str
    label: str
    why: str

    @property
    def described(self) -> str:
        """The account as a screen names it: ``<label> (<why>)``."""
        return f"{self.label} ({self.why})"


def listing_labels(accounts: Sequence[Account]) -> Mapping[str, str]:
    """Label each listed account number ``A<n>``, by its place in the listing from ``A0``.

    Args:
        accounts: The login's accounts, in ``get_all_accounts()``'s order.

    Returns:
        Each account number that is set, mapped to its label.
    """
    return {
        account.account_number: f"A{index}"
        for index, account in enumerate(accounts)
        if account.account_number
    }


def second_account(accounts: Sequence[Account], gate_number: str) -> SecondAccount | None:
    """Choose the account the internal transfer sends to.

    Args:
        accounts: The login's accounts, in ``get_all_accounts()``'s order.
        gate_number: The gate account's number.

    Returns:
        The listing's default when it passes the check (an account other than the gate
        account, ``individual``, not deactivated), else the first listed account that does;
        ``None`` when none does.
    """
    labels = listing_labels(accounts)

    def chosen(account: Account, why: str) -> SecondAccount | None:
        """``account`` as the second account when it passes the check, else ``None``."""
        number = account.account_number
        if (
            not number
            or number == gate_number
            or account.brokerage_account_type != INDIVIDUAL
            or account.deactivated is True
        ):
            return None
        return SecondAccount(number, labels[number], why)

    defaults = [account for account in accounts if account.is_default is True]
    if len(defaults) == 1 and (default := chosen(defaults[0], DEFAULT_WHY)) is not None:
        return default
    for account in accounts:
        other = chosen(account, OTHER_WHY)
        if other is not None:
            return other
    return None
