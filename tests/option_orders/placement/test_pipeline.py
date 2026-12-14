"""The effectful stages on both drivers: the option lookup, the send step, placement.

Each routine runs through the harness client's ``_run``, so on the ``AsyncClient`` run the
awaiting driver runs it. The option and account joins run on the real lookup and selection
operations over copied fixtures; the whole request list is asserted, never a prefix.
"""

import dataclasses
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    InactiveOptionError,
    IncompleteResponseError,
    OptionInstrument,
    OptionOrder,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._option_orders._placement import (
    ContractTarget,
    IdTarget,
    OrderKind,
    RawContract,
    Side,
    SingleLegArgs,
    SingleLegSpec,
    bodies,
    find_option,
    pipeline,
    place_single_leg,
    send_option_order,
    single_leg_order,
)
from tests.conftest import HttpMock
from tests.option_orders.placement.support import (
    ACCOUNT_URLS,
    CONTRACT_LOOKUP,
    DEFAULT,
    EXPIRATION,
    ID_LOOKUP,
    LISTING,
    OPTION_ID,
    OPTION_URL,
    SECOND,
    SPLIT_TICKS,
    STRIKE,
    SYMBOL,
    answer_contract_lookup,
    answer_id_lookup,
    answer_listing,
    answer_post,
    entries,
    option_page,
    option_record,
    order_answer,
    order_post,
    requests,
)

pytestmark = pytest.mark.unit

REF_ID = "00000000-0000-4000-8000-000000000000"
CONTRACT = ContractTarget(SYMBOL, EXPIRATION, Decimal(STRIKE), "call")
BODY: dict[str, Any] = {
    "account": ACCOUNT_URLS[0],
    "direction": "debit",
    "time_in_force": "gfd",
    "legs": [{"position_effect": "open", "side": "buy", "ratio_quantity": 1, "option": OPTION_URL}],
    "type": "limit",
    "trigger": "immediate",
    "price": "0.35",
    "quantity": "2",
    "override_day_trade_checks": False,
    "override_dtbp_checks": False,
    "ref_id": REF_ID,
}


@pytest.fixture
def fixed_ref_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bodies, "new_ref_id", lambda: REF_ID)


def spec(
    side: Side = "buy",
    kind: OrderKind = "limit",
    *,
    by_id: bool = False,
    limit_price: tuple[str, object] | None = ("price", "0.35"),
    stop_price: tuple[str, object] | None = None,
    **arguments: object,
) -> SingleLegSpec:
    """A spec built by the maker, as a method builds one."""
    target = IdTarget(OPTION_ID) if by_id else RawContract(SYMBOL, EXPIRATION, STRIKE, "call")
    values: dict[str, object] = {
        "quantity": 2,
        "position_effect": "open",
        "credit_or_debit": "debit",
        "time_in_force": "gfd",
        "account_number": None,
        **arguments,
    }
    args = SingleLegArgs(limit_price=limit_price, stop_price=stop_price, **values)
    return single_leg_order(side, kind, target, args)


# find_option


def test_find_option_by_contract_sends_only_the_lookups_requests(client: Client, http: HttpMock):
    answer_contract_lookup(http)

    found = client._run(find_option(client._state, CONTRACT, opening=True))

    assert isinstance(found, OptionInstrument)
    assert (found.id, found.url) == (OPTION_ID, OPTION_URL)
    assert requests(http) == CONTRACT_LOOKUP


def test_find_option_by_id_sends_only_the_by_id_read(client: Client, http: HttpMock):
    answer_id_lookup(http)

    found = client._run(find_option(client._state, IdTarget(OPTION_ID), opening=True))

    assert (found.id, found.url) == (OPTION_ID, OPTION_URL)
    assert requests(http) == ID_LOOKUP


# An option by id that isn't active. The state is synthetic: every captured option record is
# "active".


def test_find_option_by_id_refuses_an_inactive_option_when_opening(client: Client, http: HttpMock):
    answer_id_lookup(http, {**option_record(), "state": "inactive"})

    with pytest.raises(InactiveOptionError):
        client._run(find_option(client._state, IdTarget(OPTION_ID), opening=True))

    assert requests(http) == ID_LOOKUP


def test_find_option_by_id_returns_an_inactive_option_when_closing(client: Client, http: HttpMock):
    answer_id_lookup(http, {**option_record(), "state": "inactive"})

    found = client._run(find_option(client._state, IdTarget(OPTION_ID), opening=False))

    assert (found.id, found.state) == (OPTION_ID, "inactive")
    assert requests(http) == ID_LOOKUP


# send_option_order


@pytest.mark.parametrize("number", [None, SECOND], ids=["no-account", "account"])
def test_the_send_step_posts_once_and_returns_the_order(
    client: Client, http: HttpMock, number: str | None
):
    answer_post(http, number)
    body: dict[str, Any] = {**BODY}

    order = client._run(send_option_order(client._state, body, account_number=number))

    assert isinstance(order, OptionOrder)
    assert order.raw == order_answer()
    assert requests(http) == [order_post(BODY, number)]


NOT_AN_OBJECT = "OptionOrder: expected a JSON object"


@pytest.mark.parametrize(
    ("reply", "status", "body", "reason"),
    [
        pytest.param({"status": 204, "body": b""}, 204, None, "it has no body", id="empty-2xx"),
        pytest.param({"json": []}, 200, [], NOT_AN_OBJECT, id="non-object"),
        pytest.param({"json": "placed"}, 200, "placed", NOT_AN_OBJECT, id="string"),
    ],
)
def test_an_answer_that_isnt_an_order_object_raises_unexpected_after_one_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, reply: dict[str, Any], status: int, body: object, reason: str
):
    answer_post(http, **reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        client._run(send_option_order(client._state, {**BODY}, account_number=None))

    error = raised.value
    assert (error.method, error.status, error.body) == ("POST", status, body)
    assert str(error).endswith(
        f"the reply can't be read as an order ({reason}); the order may have been placed, so read "
        "the open orders and the recent order history before placing it again"
    )
    # A reply with no body is refused before any build, so nothing chains to it.
    expected_cause = None if body is None else UnreadableFieldError
    assert (None if error.__cause__ is None else type(error.__cause__)) is expected_cause
    assert requests(http) == [order_post(BODY)]


# place_single_leg


@pytest.mark.usefixtures("fixed_ref_id")
def test_a_placement_sends_the_lookup_the_listing_and_one_post(client: Client, http: HttpMock):
    answer_contract_lookup(http)
    answer_listing(http)
    answer_post(http)

    order = client._run(place_single_leg(client._state, spec()))

    assert isinstance(order, OptionOrder)
    assert order.raw == order_answer()
    assert requests(http) == [*CONTRACT_LOOKUP, LISTING, order_post(BODY)]


@pytest.mark.usefixtures("fixed_ref_id")
@pytest.mark.parametrize(
    ("order", "changes"),
    [
        pytest.param(
            {"side": "sell", "position_effect": "close", "credit_or_debit": "credit"},
            {
                "direction": "credit",
                "legs": [{**BODY["legs"][0], "position_effect": "close", "side": "sell"}],
            },
            id="sell-limit",
        ),
        pytest.param(
            {
                "kind": "stop_limit",
                "limit_price": ("limit_price", "0.40"),
                "stop_price": ("stop_price", "0.35"),
            },
            {"trigger": "stop", "price": "0.40", "stop_price": "0.35"},
            id="buy-stop-limit",
        ),
        pytest.param(
            {
                "side": "sell",
                "kind": "market",
                "limit_price": None,
                "quantity": 1,
                "position_effect": "close",
                "credit_or_debit": "credit",
            },
            {
                "direction": "credit",
                "legs": [{**BODY["legs"][0], "position_effect": "close", "side": "sell"}],
                "type": "market",
                "quantity": "1",
                "price": None,
            },
            id="sell-market",
        ),
        pytest.param(
            {"limit_price": ("price", "0.350"), "quantity": "2.0", "time_in_force": "opg"},
            {"price": "0.350", "quantity": "2.0", "time_in_force": "opg"},
            id="digits-kept",
        ),
    ],
)
def test_each_kinds_body_is_sent_exactly(
    client: Client, http: HttpMock, order: dict[str, Any], changes: dict[str, Any]
):
    answer_contract_lookup(http)
    answer_listing(http)
    answer_post(http)
    # A change to None removes the field.
    expected = {key: value for key, value in {**BODY, **changes}.items() if value is not None}

    client._run(place_single_leg(client._state, spec(**order)))

    assert requests(http) == [*CONTRACT_LOOKUP, LISTING, order_post(expected)]


@pytest.mark.usefixtures("fixed_ref_id")
def test_a_by_id_placement_reads_only_the_option_by_id(client: Client, http: HttpMock):
    answer_id_lookup(http)
    answer_listing(http)
    answer_post(http)

    client._run(place_single_leg(client._state, spec(by_id=True)))

    assert requests(http) == [*ID_LOOKUP, LISTING, order_post(BODY)]


@pytest.mark.usefixtures("fixed_ref_id")
def test_a_given_account_is_matched_on_the_listing_queried_and_sent(client: Client, http: HttpMock):
    answer_contract_lookup(http)
    answer_listing(http, entries())
    answer_post(http, SECOND)

    client._run(place_single_leg(client._state, spec(account_number=SECOND)))

    assert requests(http) == [
        *CONTRACT_LOOKUP,
        LISTING,
        order_post({**BODY, "account": ACCOUNT_URLS[1]}, SECOND),
    ]


def test_the_default_account_is_the_marked_one_listed_last(client: Client, http: HttpMock):
    answer_contract_lookup(http)
    answer_listing(http)
    answer_post(http)

    client._run(place_single_leg(client._state, spec()))

    assert requests(http)[-1][3]["account"] == f"https://api.robinhood.com/accounts/{DEFAULT}/"


# An off-tick price stops after the lookup: no account read, no POST


@pytest.mark.parametrize(
    ("order", "refused"),
    [
        pytest.param({"limit_price": ("price", "0.37")}, "price is 0.37", id="limit"),
        pytest.param(
            {
                "kind": "stop_limit",
                "limit_price": ("limit_price", "0.40"),
                "stop_price": ("stop_price", "1.62"),
            },
            "stop_price is 1.62",
            id="stop-price",
        ),
        pytest.param(
            {
                "kind": "stop_limit",
                "limit_price": ("limit_price", "0.37"),
                "stop_price": ("stop_price", "1.62"),
            },
            "limit_price is 0.37",
            id="limit-price-first",
        ),
    ],
)
def test_an_off_tick_price_is_refused_after_the_lookup_and_before_the_account_read(
    client: Client, http: HttpMock, order: dict[str, Any], refused: str
):
    answer_contract_lookup(http)
    # Answered, so only the stage order keeps them unsent.
    answer_listing(http)
    answer_post(http)

    with pytest.raises(ValueError, match=rf"^{refused}, not a multiple of the option's tick 0\.05"):
        client._run(place_single_leg(client._state, spec(**order)))

    assert requests(http) == CONTRACT_LOOKUP


def test_each_stop_limit_price_is_checked_against_its_own_band(client: Client, http: HttpMock):
    answer_id_lookup(http, option_record(min_ticks=SPLIT_TICKS))
    answer_listing(http)
    answer_post(http)

    with pytest.raises(ValueError, match=r"^stop_price is 3\.01, .* at or above 3\.00$"):
        client._run(
            place_single_leg(
                client._state,
                spec(
                    kind="stop_limit",
                    by_id=True,
                    limit_price=("limit_price", "0.37"),
                    stop_price=("stop_price", "3.01"),
                ),
            )
        )

    assert requests(http) == ID_LOOKUP


@pytest.mark.usefixtures("fixed_ref_id")
def test_an_option_without_ticks_takes_any_whole_cent_price(client: Client, http: HttpMock):
    answer_contract_lookup(http, option_page(min_ticks=None))
    answer_listing(http)
    answer_post(http)

    client._run(place_single_leg(client._state, spec(limit_price=("price", "0.37"))))

    assert requests(http) == [*CONTRACT_LOOKUP, LISTING, order_post({**BODY, "price": "0.37"})]


# The option's url, narrowed without a placeholder


def test_an_option_without_a_url_raises_before_the_account_read(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    record = option_record()
    del record["url"]

    def find_without_url(
        state: ClientState, target: object, *, opening: bool
    ) -> Routine[OptionInstrument]:
        yield from ()
        return build(OptionInstrument, record)

    monkeypatch.setattr(pipeline, "find_option", find_without_url)
    answer_listing(http)
    answer_post(http)

    with pytest.raises(IncompleteResponseError) as raised:
        client._run(place_single_leg(client._state, spec()))

    assert raised.value.field == "url"
    assert http.calls == []


# The opening rule, decided by exclusion


def test_a_position_effect_other_than_close_gets_the_opening_rule(client: Client, http: HttpMock):
    # "OPEN" is neither "open" nor "close": single_leg_order refuses it, so only a spec built
    # in code carries it. The state is synthetic: every captured option record is "active".
    answer_id_lookup(http, {**option_record(), "state": "inactive"})
    answer_listing(http)
    answer_post(http)
    opening = dataclasses.replace(spec(by_id=True), position_effect="OPEN")

    with pytest.raises(InactiveOptionError):
        client._run(place_single_leg(client._state, opening))

    assert requests(http) == ID_LOOKUP
