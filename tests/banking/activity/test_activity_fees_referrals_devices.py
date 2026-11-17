"""Subscription fees, referrals and notification devices (CAP-003 ST-002).

Each read sends one GET with no query string and returns its models from the committed
page; fields the stories keep out of attributes stay in ``raw``. Every case runs on both
clients.
"""

import datetime
from decimal import Decimal
from typing import Any, NamedTuple

import pytest

from greenrobin_stocks import (
    Client,
    NotificationDevice,
    Referral,
    ReferralReward,
    ReferralRewardStock,
    SubscriptionFee,
    SubscriptionFeeRefund,
    UnreadableFieldError,
)
from tests.banking.activity.support import (
    NOTIFICATION_DEVICES_URL,
    REFERRALS_URL,
    SUBSCRIPTION_FEES_URL,
    first_record,
    fixture,
    only_get,
    page,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

UTC = datetime.timedelta(0)
# The committed fixtures' synthetic timestamps all name this instant.
STAMP = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)

# The reward-stock fields some committed referrals send as null.
NULLABLE_STOCK_FIELDS = [
    "symbol",
    "cost_basis",
    "instrument_url",
    "instrument_uuid",
    "uuid",
    "received_at",
]


def assert_utc(stamp: datetime.datetime | None) -> None:
    """A timezone-aware timestamp at the fixtures' instant."""
    assert stamp == STAMP
    assert stamp is not None
    assert stamp.utcoffset() == UTC


# AC-002-1: subscription fees from the committed page


def test_the_committed_fee_page_reads_one_subscription_fee_per_record(
    client: Client, http: HttpMock
):
    records = fixture("get_subscription_fees")["results"]
    http.get(SUBSCRIPTION_FEES_URL, json=fixture("get_subscription_fees"))

    fees = client.get_subscription_fees()

    only_get(http, SUBSCRIPTION_FEES_URL)
    assert len(fees) == len(records)
    assert all(type(fee) is SubscriptionFee for fee in fees)
    assert [fee.raw for fee in fees] == records
    first, second = fees[0], fees[1]
    assert first.id == records[0]["id"]
    assert first.url == records[0]["url"]
    assert first.subscription == records[0]["subscription"]
    assert first.state == records[0]["state"]
    assert first.account_number == records[0]["account_number"]
    assert first.amount == Decimal("1.55")
    assert str(first.credit) == str(first.carry_forward_credit) == "0.00"
    assert isinstance(first.credit, Decimal)
    assert isinstance(first.carry_forward_credit, Decimal)
    assert first.date == datetime.date(2026, 1, 2)
    assert_utc(first.created_at)
    assert first.refunds is not None
    [refund] = first.refunds
    assert type(refund) is SubscriptionFeeRefund
    assert refund.amount == Decimal("0.55")
    assert_utc(refund.created_at)
    assert refund.name == records[0]["refunds"][0]["name"]
    assert refund.raw == records[0]["refunds"][0]
    assert second.refunds == []


# AC-002-2: referrals from the committed page


def test_the_committed_referral_page_reads_one_referral_per_record(client: Client, http: HttpMock):
    records = fixture("get_referrals")["results"]
    http.get(REFERRALS_URL, json=fixture("get_referrals"))

    referrals = client.get_referrals()

    only_get(http, REFERRALS_URL)
    assert len(referrals) == len(records)
    assert all(type(referral) is Referral for referral in referrals)
    assert [referral.raw for referral in referrals] == records
    referral, record = referrals[0], records[0]
    assert referral.id == record["id"]
    assert referral.campaign == record["campaign"]
    assert referral.experiment == record["experiment"]
    assert referral.direction == "from"
    assert referral.state == record["state"]
    assert record["url"].startswith("http://")
    assert referral.url == record["url"]
    assert referral.state_description is None
    assert referral.remind_url is None
    assert referral.can_remind is False
    for stamp in (referral.created_at, referral.updated_at, referral.to_state_received_at):
        assert_utc(stamp)
    reward = referral.reward
    assert type(reward) is ReferralReward
    assert reward.stocks is not None
    [stock] = reward.stocks
    expected = record["reward"]["stocks"][0]
    assert type(stock) is ReferralRewardStock
    assert stock.symbol == expected["symbol"]
    assert stock.state == expected["state"]
    assert stock.state_description == expected["state_description"]
    assert stock.quantity == Decimal(1)
    assert isinstance(stock.quantity, Decimal)
    assert stock.cost_basis == Decimal("1.40000")
    assert stock.claimable is False
    assert stock.random is True
    assert stock.instrument_url == expected["instrument_url"]
    assert stock.instrument_uuid == expected["instrument_uuid"]
    assert stock.uuid == expected["uuid"]
    assert_utc(stock.received_at)


def test_a_referrals_cash_reward_and_other_user_are_in_raw_only(client: Client, http: HttpMock):
    record = first_record("get_referrals")
    http.get(REFERRALS_URL, json=fixture("get_referrals"))

    referral = client.get_referrals()[0]

    assert "cash" in referral.raw["reward"]
    assert referral.raw["other_user"] == record["other_user"]
    with pytest.raises(AttributeError):
        getattr(referral, "other_user")  # noqa: B009 -- the lookup is the case
    assert referral.reward is not None
    with pytest.raises(AttributeError):
        getattr(referral.reward, "cash")  # noqa: B009 -- the lookup is the case


# AC-002-2b: null reward-stock fields read as absent


def test_the_committed_referrals_with_null_stock_fields_read_them_absent(
    client: Client, http: HttpMock
):
    records = fixture("get_referrals")["results"]
    nulled = [
        index
        for index, record in enumerate(records)
        if any(record["reward"]["stocks"][0][f] is None for f in NULLABLE_STOCK_FIELDS)
    ]
    assert nulled, "the committed page holds referrals whose stock fields are null"
    http.get(REFERRALS_URL, json=fixture("get_referrals"))

    referrals = client.get_referrals()

    for index in nulled:
        reward = referrals[index].reward
        assert reward is not None
        assert reward.stocks is not None
        stock = reward.stocks[0]
        expected = records[index]["reward"]["stocks"][0]
        for field in NULLABLE_STOCK_FIELDS:
            if expected[field] is None:
                assert getattr(stock, field) is None


# AC-002-3: notification devices from the committed page


def test_the_committed_device_page_reads_two_devices_after_one_get(client: Client, http: HttpMock):
    body = fixture("get_notifications")
    assert body["next"] == ""
    records = body["results"]
    http.get(NOTIFICATION_DEVICES_URL, json=body)

    devices = client.get_notifications()

    only_get(http, NOTIFICATION_DEVICES_URL)
    assert len(devices) == 2
    for device, record in zip(devices, records, strict=True):
        assert type(device) is NotificationDevice
        assert device.id == record["id"]
        assert device.identifier == record["identifier"]
        assert device.type == record["type"]
        assert device.url == record["url"]
        assert device.raw["token"] == record["token"]
        assert device.raw["arn"] == record["arn"]
        for name in ("token", "arn"):
            with pytest.raises(AttributeError):
                getattr(device, name)


# AC-002-5: fee and referral fields that can't be read


def _fee(**overrides: Any) -> dict[str, Any]:
    record = first_record("get_subscription_fees")
    record.update(overrides)
    return record


def _referral_with_quantity(quantity: object) -> dict[str, Any]:
    record = first_record("get_referrals")
    record["reward"]["stocks"][0]["quantity"] = quantity
    return record


class Unreadable(NamedTuple):
    """One unreadable-field case: the read, the record it answers, the path and value."""

    url: str
    name: str
    record: dict[str, Any]
    path: str
    value: str


UNREADABLE = [
    Unreadable(
        SUBSCRIPTION_FEES_URL,
        "get_subscription_fees",
        _fee(amount="abc"),
        "SubscriptionFee.amount",
        "abc",
    ),
    Unreadable(
        SUBSCRIPTION_FEES_URL,
        "get_subscription_fees",
        _fee(date="01/02/2026"),
        "SubscriptionFee.date",
        "01/02/2026",
    ),
    Unreadable(
        REFERRALS_URL,
        "get_referrals",
        {**first_record("get_referrals"), "can_remind": "yes"},
        "Referral.can_remind",
        "yes",
    ),
    Unreadable(
        REFERRALS_URL,
        "get_referrals",
        _referral_with_quantity("one"),
        "Referral.reward.stocks[0].quantity",
        "one",
    ),
]


@pytest.mark.parametrize("case", UNREADABLE, ids=lambda c: c.path)
def test_an_unreadable_field_raises_naming_its_path_without_the_value(
    client: Client, http: HttpMock, case: Unreadable
):
    http.get(case.url, json=page([case.record]))
    method: Any = getattr(client, case.name)

    with pytest.raises(UnreadableFieldError) as caught:
        method()

    message = str(caught.value)
    assert message.startswith(f"{case.path}: ")
    assert case.value not in message
    assert case.value not in caught.value.args[0]


# AC-002-5b: states never seen read as sent


def test_a_fee_state_never_seen_reads_as_sent(client: Client, http: HttpMock):
    http.get(SUBSCRIPTION_FEES_URL, json=page([_fee(state="refunded")]))

    [fee] = client.get_subscription_fees()

    assert fee.state == "refunded"


def test_a_referral_state_never_seen_reads_as_sent(client: Client, http: HttpMock):
    http.get(REFERRALS_URL, json=page([{**first_record("get_referrals"), "state": "expired"}]))

    [referral] = client.get_referrals()

    assert referral.state == "expired"
