"""Activity: card transactions, payments, fees, referrals and devices.

The reads are on both clients, each guarded and one line over
``greenrobin_stocks._banking._paged_read.read_records``, which returns every page or
raises. The models of ``models`` are this sub-package's exports. The rules every banking
sub-package follows are in ``greenrobin_stocks._banking``.
"""

from greenrobin_stocks._banking._activity.models import (
    CardTransaction,
    InterestPayment,
    MarginInterestCharge,
    NotificationDevice,
    Referral,
    ReferralReward,
    ReferralRewardStock,
    StockLoanPayment,
    SubscriptionFee,
    SubscriptionFeeRefund,
)
from greenrobin_stocks._banking._activity.urls import (
    CARD_TRANSACTIONS_URL,
    INTEREST_PAYMENTS_URL,
    MARGIN_INTEREST_URL,
    NOTIFICATION_DEVICES_URL,
    REFERRALS_URL,
    STOCK_LOAN_PAYMENTS_URL,
    SUBSCRIPTION_FEES_URL,
)
from greenrobin_stocks._banking._paged_read import read_records
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login

# In the models' order of definition, not sorted.
__all__: list[str] = [  # noqa: RUF022
    "CardTransaction",
    "StockLoanPayment",
    "InterestPayment",
    "MarginInterestCharge",
    "SubscriptionFeeRefund",
    "SubscriptionFee",
    "ReferralRewardStock",
    "ReferralReward",
    "Referral",
    "NotificationDevice",
]

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The activity reads on ``Client``."""

    @requires_login
    def get_card_transactions(self) -> list[CardTransaction]:
        """List the debit card's transactions, from every page, with no filter.

        Only ``direction``, ``state`` and ``amount`` are modelled; every other key stays in
        ``.raw``.

        Returns:
            Every ``CardTransaction``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_records(self._state, CARD_TRANSACTIONS_URL, CardTransaction))

    @requires_login
    def get_stock_loan_payments(self) -> list[StockLoanPayment]:
        """List the payments for shares lent out through stock lending, from every page.

        Each record's fields are reachable through ``raw``: ``StockLoanPayment`` declares
        none; its docstring says why.

        Returns:
            Every ``StockLoanPayment``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_records(self._state, STOCK_LOAN_PAYMENTS_URL, StockLoanPayment))

    @requires_login
    def get_interest_payments(self) -> list[InterestPayment]:
        """List the interest payments on uninvested cash, from every page.

        Each payment names the account it was paid to (``account_number``).

        Returns:
            Every ``InterestPayment``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_records(self._state, INTEREST_PAYMENTS_URL, InterestPayment))

    @requires_login
    def get_margin_interest(self) -> list[MarginInterestCharge]:
        """List the interest charges on money borrowed on margin, from every page.

        Each record's fields are reachable through ``raw``: ``MarginInterestCharge`` declares
        none; its docstring says why.

        Returns:
            Every ``MarginInterestCharge``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_records(self._state, MARGIN_INTEREST_URL, MarginInterestCharge))

    @requires_login
    def get_subscription_fees(self) -> list[SubscriptionFee]:
        """List the subscription fees, such as Robinhood Gold's, from every page.

        Each fee names its account (``account_number``), so a caller can keep one
        account's fees.

        Returns:
            Every ``SubscriptionFee``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_records(self._state, SUBSCRIPTION_FEES_URL, SubscriptionFee))

    @requires_login
    def get_referrals(self) -> list[Referral]:
        """List the login's referrals, both those it sent and those it received, from every page.

        Returns:
            Every ``Referral``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_records(self._state, REFERRALS_URL, Referral))

    @requires_login
    def get_notifications(self) -> list[NotificationDevice]:
        """List the devices registered for push notifications, from every page.

        The method keeps 3.4.16's name, so a 3.x caller finds it, though it returns devices,
        not notifications. Each device's push ``token`` and ``arn`` are in ``raw`` only.

        Returns:
            Every ``NotificationDevice``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_records(self._state, NOTIFICATION_DEVICES_URL, NotificationDevice))


class AsyncMethods(AsyncCore):
    """The activity reads on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_card_transactions(self) -> list[CardTransaction]:
        """List the debit card's transactions, from every page, with no filter.

        Only ``direction``, ``state`` and ``amount`` are modelled; every other key stays in
        ``.raw``.

        Returns:
            Every ``CardTransaction``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_records(self._state, CARD_TRANSACTIONS_URL, CardTransaction))

    @requires_login
    async def get_stock_loan_payments(self) -> list[StockLoanPayment]:
        """List the payments for shares lent out through stock lending, from every page.

        Each record's fields are reachable through ``raw``: ``StockLoanPayment`` declares
        none; its docstring says why.

        Returns:
            Every ``StockLoanPayment``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_records(self._state, STOCK_LOAN_PAYMENTS_URL, StockLoanPayment))

    @requires_login
    async def get_interest_payments(self) -> list[InterestPayment]:
        """List the interest payments on uninvested cash, from every page.

        Each payment names the account it was paid to (``account_number``).

        Returns:
            Every ``InterestPayment``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_records(self._state, INTEREST_PAYMENTS_URL, InterestPayment))

    @requires_login
    async def get_margin_interest(self) -> list[MarginInterestCharge]:
        """List the interest charges on money borrowed on margin, from every page.

        Each record's fields are reachable through ``raw``: ``MarginInterestCharge`` declares
        none; its docstring says why.

        Returns:
            Every ``MarginInterestCharge``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_records(self._state, MARGIN_INTEREST_URL, MarginInterestCharge))

    @requires_login
    async def get_subscription_fees(self) -> list[SubscriptionFee]:
        """List the subscription fees, such as Robinhood Gold's, from every page.

        Each fee names its account (``account_number``), so a caller can keep one
        account's fees.

        Returns:
            Every ``SubscriptionFee``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_records(self._state, SUBSCRIPTION_FEES_URL, SubscriptionFee))

    @requires_login
    async def get_referrals(self) -> list[Referral]:
        """List the login's referrals, both those it sent and those it received, from every page.

        Returns:
            Every ``Referral``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_records(self._state, REFERRALS_URL, Referral))

    @requires_login
    async def get_notifications(self) -> list[NotificationDevice]:
        """List the devices registered for push notifications, from every page.

        The method keeps 3.4.16's name, so a 3.x caller finds it, though it returns devices,
        not notifications. Each device's push ``token`` and ``arn`` are in ``raw`` only.

        Returns:
            Every ``NotificationDevice``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(
            read_records(self._state, NOTIFICATION_DEVICES_URL, NotificationDevice)
        )
