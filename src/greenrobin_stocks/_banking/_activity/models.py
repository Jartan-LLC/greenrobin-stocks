"""The activity reads' response models: one class per kind of record, nested ones first."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    date_field,
    id_field,
    model_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class CardTransaction(Model):
    """One transaction on the debit card.

    The fields follow the shape other libraries report for this endpoint: no recorded
    reply has shown them. Every field may be ``None`` when Robinhood leaves it out or sends
    it empty.

    Attributes:
        id: The transaction's id, as text.
        description: What the transaction was for, as text.
        category: The transaction's category, as text.
        direction: ``debit`` or ``credit``, as text.
        state: The transaction's state, such as ``completed`` or ``pending``, as text.
        amount: The amount, an exact ``Decimal``.
        initiated_at: When it was initiated, a timezone-aware ``datetime``.
        completed_at: When it completed, a timezone-aware ``datetime``.

    Every other field Robinhood sends is in ``raw``.
    """

    id: str | None = text_field()
    description: str | None = text_field()
    category: str | None = text_field()
    direction: str | None = text_field()
    state: str | None = text_field()
    amount: Decimal | None = number_field()
    initiated_at: datetime.datetime | None = timestamp_field()
    completed_at: datetime.datetime | None = timestamp_field()


class StockLoanPayment(Model):
    """One payment for shares lent out through stock lending.

    No populated record has been seen, so the model declares no field: every field
    Robinhood sends is in ``raw``.
    """


class InterestPaymentAmount(Model):
    """The amount of one interest payment.

    Attributes:
        amount: The amount, an exact ``Decimal``.
        currency_code: The currency's code, as text.
        currency_id: The currency's id, a UUID.

    Every other field Robinhood sends is in ``raw``.
    """

    amount: Decimal | None = number_field()
    currency_code: str | None = text_field()
    currency_id: str | None = id_field()


class InterestPayment(Model):
    """One interest payment on uninvested cash.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty.

    Attributes:
        id: The payment's id, a UUID.
        account_number: The number of the account it was paid to, as text.
        direction: ``credit``, or another direction as text.
        payout_type: The kind of payout, as text.
        reason: Why it was paid, as text.
        pay_date: When it was paid, a timezone-aware ``datetime``.
        pay_period_start: When the period it pays for began, a timezone-aware
            ``datetime``.
        pay_period_end: When that period ended, a timezone-aware ``datetime``.
        amount: The amount, an ``InterestPaymentAmount``.

    Every other field Robinhood sends is in ``raw``.
    """

    id: str | None = id_field()
    account_number: str | None = text_field()
    direction: str | None = text_field()
    payout_type: str | None = text_field()
    reason: str | None = text_field()
    pay_date: datetime.datetime | None = timestamp_field()
    pay_period_start: datetime.datetime | None = timestamp_field()
    pay_period_end: datetime.datetime | None = timestamp_field()
    amount: InterestPaymentAmount | None = model_field(InterestPaymentAmount)


class MarginInterestCharge(Model):
    """One charge of interest on money borrowed on margin.

    No populated record has been seen, so the model declares no field: every field
    Robinhood sends is in ``raw``.
    """


class SubscriptionFeeRefund(Model):
    """One refund of a subscription fee.

    Attributes:
        amount: The amount refunded, an exact ``Decimal``.
        created_at: When it was made, a timezone-aware ``datetime``.
        name: The refund's name, as text.

    Every other field Robinhood sends is in ``raw``.
    """

    amount: Decimal | None = number_field()
    created_at: datetime.datetime | None = timestamp_field()
    name: str | None = text_field()


class SubscriptionFee(Model):
    """One fee charged for a subscription, such as Robinhood Gold.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty.

    Attributes:
        id: The fee's id, a UUID.
        url: The fee's record URL, as text.
        subscription: The URL of the subscription it was charged for, as text.
        state: The fee's state, such as ``posted``, as text.
        account_number: The number of the account it was charged to, as text.
        amount: The amount charged, an exact ``Decimal``.
        credit: The credit applied to it, an exact ``Decimal``.
        carry_forward_credit: The credit carried to the next fee, an exact ``Decimal``.
        date: The day it was charged, a ``datetime.date``.
        created_at: When it was created, a timezone-aware ``datetime``.
        refunds: Its refunds, a list of ``SubscriptionFeeRefund``; ``[]`` when there is
            none.

    Every other field Robinhood sends is in ``raw``.
    """

    id: str | None = id_field()
    url: str | None = text_field()
    subscription: str | None = text_field()
    state: str | None = text_field()
    account_number: str | None = text_field()
    amount: Decimal | None = number_field()
    credit: Decimal | None = number_field()
    carry_forward_credit: Decimal | None = number_field()
    date: datetime.date | None = date_field()
    created_at: datetime.datetime | None = timestamp_field()
    refunds: list[SubscriptionFeeRefund] | None = model_list_field(SubscriptionFeeRefund)


class ReferralRewardStock(Model):
    """One stock given as a referral reward.

    Every field may be ``None`` when Robinhood leaves it out or sends it null, as it does
    for a reward not yet granted.

    Attributes:
        symbol: The stock's ticker, as text.
        state: The reward's state, such as ``granted`` or ``pending``, as text.
        state_description: What the state means, as text.
        instrument_url: The stock's instrument URL, as text.
        quantity: The number of shares, an exact ``Decimal``.
        cost_basis: The cost basis of the shares, an exact ``Decimal``.
        claimable: Whether the reward can be claimed, a ``bool``.
        random: Whether the stock was picked at random, a ``bool``.
        instrument_uuid: The stock's instrument id, a UUID.
        uuid: The reward's id, a UUID.
        received_at: When it was received, a timezone-aware ``datetime``.

    Every other field Robinhood sends is in ``raw``.
    """

    symbol: str | None = text_field()
    state: str | None = text_field()
    state_description: str | None = text_field()
    instrument_url: str | None = text_field()
    quantity: Decimal | None = number_field()
    cost_basis: Decimal | None = number_field()
    claimable: bool | None = boolean_field()
    random: bool | None = boolean_field()
    instrument_uuid: str | None = id_field()
    uuid: str | None = id_field()
    received_at: datetime.datetime | None = timestamp_field()


class ReferralReward(Model):
    """The reward of one referral.

    Attributes:
        stocks: The stocks given, a list of ``ReferralRewardStock``.

    Every other field Robinhood sends, the cash reward included, is in ``raw``.
    """

    stocks: list[ReferralRewardStock] | None = model_list_field(ReferralRewardStock)


class Referral(Model):
    """One referral, from the login to someone else or to the login from someone else.

    Every field may be ``None`` when Robinhood leaves it out or sends it empty.

    Attributes:
        id: The referral's id, a UUID.
        campaign: The referral campaign, as text.
        experiment: The experiment it belongs to, as text.
        direction: ``from`` or ``to``, as text.
        state: The referral's state, such as ``received`` or ``pending``, as text.
        state_description: What the state means, as text.
        url: The referral's record URL, exactly as Robinhood sends it.
        remind_url: The URL that sends the other person a reminder, as text.
        can_remind: Whether a reminder can be sent, a ``bool``.
        created_at: When it was created, a timezone-aware ``datetime``.
        updated_at: When it last changed, a timezone-aware ``datetime``.
        to_state_received_at: When it reached the received state, a timezone-aware
            ``datetime``.
        reward: Its reward, a ``ReferralReward``.

    Every other field Robinhood sends is in ``raw``, the other person's name
    (``other_user``) included.
    """

    id: str | None = id_field()
    campaign: str | None = text_field()
    experiment: str | None = text_field()
    direction: str | None = text_field()
    state: str | None = text_field()
    state_description: str | None = text_field()
    url: str | None = text_field()
    remind_url: str | None = text_field()
    can_remind: bool | None = boolean_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    to_state_received_at: datetime.datetime | None = timestamp_field()
    reward: ReferralReward | None = model_field(ReferralReward)


class NotificationDevice(Model):
    """One device registered to receive the login's push notifications.

    Attributes:
        id: The device's id, a UUID.
        identifier: The device's identifier, as text.
        type: The kind of device, such as ``ios_release``, as text.
        url: The device's record URL, as text.

    Every other field Robinhood sends is in ``raw``. The push ``token`` and ``arn``, which
    address pushes to the device, are in ``raw`` only, so no ``repr`` or debug print shows
    them.
    """

    id: str | None = id_field()
    identifier: str | None = text_field()
    type: str | None = text_field()
    url: str | None = text_field()
