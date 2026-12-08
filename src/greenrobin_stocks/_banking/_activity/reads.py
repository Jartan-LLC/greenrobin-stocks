"""The activity reads' URLs; each read runs ``_bank_records.read_records`` on one."""

from typing import Final

CARD_TRANSACTIONS_URL: Final[str] = "https://minerva.robinhood.com/history/transactions/"
STOCK_LOAN_PAYMENTS_URL: Final[str] = "https://api.robinhood.com/accounts/stock_loan_payments/"
INTEREST_PAYMENTS_URL: Final[str] = "https://api.robinhood.com/accounts/sweeps/"
MARGIN_INTEREST_URL: Final[str] = "https://api.robinhood.com/cash_journal/margin_interest_charges/"
SUBSCRIPTION_FEES_URL: Final[str] = "https://api.robinhood.com/subscription/subscription_fees/"
REFERRALS_URL: Final[str] = "https://api.robinhood.com/midlands/referral/"
NOTIFICATION_DEVICES_URL: Final[str] = "https://api.robinhood.com/notifications/devices/"
