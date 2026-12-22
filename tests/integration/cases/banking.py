"""Read cases and never-call entries of the banking area."""

from greenrobin_stocks._banking._bank_records import BankAccount
from tests.integration.cases import first, given
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase


def _bank_account_info(ctx: CaseContext) -> object:
    account = first(ctx.source_value, BankAccount)
    return ctx.client.get_bank_account_info(given(account.id))


CASES = (
    ReadCase("get_linked_bank_accounts", lambda ctx: ctx.client.get_linked_bank_accounts()),
    ReadCase("get_bank_transfers", lambda ctx: ctx.client.get_bank_transfers()),
    ReadCase("get_unified_transfers", lambda ctx: ctx.client.get_unified_transfers()),
    ReadCase("get_card_transactions", lambda ctx: ctx.client.get_card_transactions()),
    ReadCase("get_interest_payments", lambda ctx: ctx.client.get_interest_payments()),
    ReadCase("get_margin_interest", lambda ctx: ctx.client.get_margin_interest()),
    ReadCase("get_notification_devices", lambda ctx: ctx.client.get_notification_devices()),
    ReadCase("get_referrals", lambda ctx: ctx.client.get_referrals()),
    ReadCase("get_stock_loan_payments", lambda ctx: ctx.client.get_stock_loan_payments()),
    ReadCase("get_subscription_fees", lambda ctx: ctx.client.get_subscription_fees()),
    ReadCase("get_bank_account_info", _bank_account_info, source="get_linked_bank_accounts"),
)

NEVER_CALL = (
    NeverCall("deposit_funds_to_robinhood_account", Kind.MONEY),
    NeverCall("withdraw_funds_to_bank_account", Kind.MONEY),
    NeverCall("transfer_funds_between_accounts", Kind.MONEY),
    NeverCall("unlink_bank_account", Kind.ACCOUNT_EDIT),
)
