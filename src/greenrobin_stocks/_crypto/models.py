"""The crypto models: the crypto account, currencies, pairs, quotes, bars, positions and orders."""

from datetime import datetime
from decimal import Decimal
from typing import TypeVar, cast

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    converted_field,
    count_field,
    id_field,
    model_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class CryptoAccount(Model):
    """The login's crypto account, as ``load_crypto_profile`` reads it.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.

    Attributes:
        id: The crypto account's id.
        user_id: The id of the user the account belongs to.
        status: The account's status.
        status_reason_code: Why the account has its status.
        apex_account_number: The account's number at the clearing firm.
        rhs_account_number: The account's Robinhood Securities number.
        created_at: When the account was opened.
        updated_at: When the account last changed.
    """

    id: str | None = text_field()
    user_id: str | None = text_field()
    status: str | None = text_field()
    status_reason_code: str | None = text_field()
    apex_account_number: str | None = text_field()
    rhs_account_number: str | None = text_field()
    created_at: datetime | None = timestamp_field()
    updated_at: datetime | None = timestamp_field()


class CryptoCurrency(Model):
    """One currency of a crypto pair: the asset traded, or the currency it is quoted in.

    Attributes:
        id: The currency's id, a hyphenated UUID.
        code: The currency's code, such as ``"DOGE"`` or ``"USD"``.
        name: The currency's name.
        type: The currency's type, such as ``"cryptocurrency"`` or ``"fiat"``.
        increment: The smallest step of the currency.
        brand_color: Robinhood's ``brand_color`` value.
        crypto_type: Robinhood's ``crypto_type`` value.
        display_code: Robinhood's ``display_code`` value.
        display_only: Robinhood's ``display_only`` value.
    """

    id: str | None = id_field()
    code: str | None = text_field()
    name: str | None = text_field()
    type: str | None = text_field()
    increment: Decimal | None = number_field()
    brand_color: str | None = text_field()
    crypto_type: str | None = text_field()
    display_code: str | None = text_field()
    display_only: bool | None = boolean_field()


def _items(value: object) -> list[object]:
    if not isinstance(value, list):
        msg = "expected a list"
        raise TypeError(msg)
    return list(cast("list[object]", value))


def _texts(value: object) -> list[str]:
    items = _items(value)
    if not all(isinstance(item, str) for item in items):
        msg = "expected strings"
        raise TypeError(msg)
    return cast("list[str]", items)


_Item = TypeVar("_Item")


def _present_item(item: _Item | None) -> _Item:
    if item is None:  # the kind reads a null or empty item as None
        msg = "expected no null or empty item"
        raise TypeError(msg)
    return item


# These two models each read one item of a list of numbers by their field kind's own rule, as
# a scalar field of that kind is read.
class _WholeNumber(Model):
    count: int | None = count_field()


class _DecimalNumber(Model):
    number: Decimal | None = number_field()


def _whole_numbers(value: object) -> list[int]:
    return [_present_item(build(_WholeNumber, {"count": item}).count) for item in _items(value)]


def _decimal_numbers(value: object) -> list[Decimal]:
    return [_present_item(build(_DecimalNumber, {"number": item}).number) for item in _items(value)]


class CryptoCurrencyPair(Model):
    """One crypto currency pair, such as DOGE quoted in USD, with its order increments.

    Fields not listed here stay reachable through ``.raw``. This field came back ``null`` or
    empty in every live read, so it stays in ``.raw``: ``alternate_settlement_currency_codes``.
    The Limitations page's "Response fields" section says which accounts were read.

    Attributes:
        id: The pair's id, a hyphenated UUID: the ``crypto_id`` other methods take.
        symbol: The pair's symbol, such as ``"DOGE-USD"``.
        name: The pair's name.
        tradability: Whether the pair can be traded, such as ``"tradable"``.
        display_only: Whether the pair is only shown, not traded.
        min_order_price_increment: The step an order's price must be a multiple of.
        min_order_quantity_increment: The step an order's quantity must be a multiple of.
        min_order_size: The pair's minimum order size as Robinhood reports it.
        max_order_size: The pair's maximum order size as Robinhood reports it.
        asset_currency: The currency traded.
        quote_currency: The currency the pair is priced in.
        display_symbol: Robinhood's ``display_symbol`` value.
        features: Robinhood's ``features`` value.
        is_stablecoin: Robinhood's ``is_stablecoin`` value.
        market_orders_only: Robinhood's ``market_orders_only`` value.
        min_fee_order_quote_amount: Robinhood's ``min_fee_order_quote_amount`` value.
        min_order_quote_amount: Robinhood's ``min_order_quote_amount`` value.
        order_book_default_zoom_index: Robinhood's ``order_book_default_zoom_index`` value.
        order_book_min_tick_size: Robinhood's ``order_book_min_tick_size`` value.
        order_book_starting_bin_size: Robinhood's ``order_book_starting_bin_size`` value.
        order_book_zoom_multipliers: Robinhood's ``order_book_zoom_multipliers`` value.
        price_stepper_increment: Robinhood's ``price_stepper_increment`` value.
        quantity_stepper_increment: Robinhood's ``quantity_stepper_increment`` value.
        supported_monetization_models: Robinhood's ``supported_monetization_models`` value.
        type: Robinhood's ``type`` value.
    """

    id: str | None = id_field()
    symbol: str | None = text_field()
    name: str | None = text_field()
    tradability: str | None = text_field()
    display_only: bool | None = boolean_field()
    min_order_price_increment: Decimal | None = number_field()
    min_order_quantity_increment: Decimal | None = number_field()
    min_order_size: Decimal | None = number_field()
    max_order_size: Decimal | None = number_field()
    asset_currency: CryptoCurrency | None = model_field(CryptoCurrency)
    quote_currency: CryptoCurrency | None = model_field(CryptoCurrency)
    display_symbol: str | None = text_field()
    features: list[int] | None = converted_field(_whole_numbers, "a list of whole numbers")
    is_stablecoin: bool | None = boolean_field()
    market_orders_only: bool | None = boolean_field()
    min_fee_order_quote_amount: Decimal | None = number_field()
    min_order_quote_amount: Decimal | None = number_field()
    order_book_default_zoom_index: int | None = count_field()
    order_book_min_tick_size: Decimal | None = number_field()
    order_book_starting_bin_size: Decimal | None = number_field()
    order_book_zoom_multipliers: list[Decimal] | None = converted_field(
        _decimal_numbers, "a list of decimal numbers"
    )
    price_stepper_increment: Decimal | None = number_field()
    quantity_stepper_increment: Decimal | None = number_field()
    supported_monetization_models: list[str] | None = converted_field(_texts, "a list of strings")
    type: str | None = text_field()


class CryptoQuote(Model):
    """A crypto pair's quote.

    Attributes:
        id: The pair's id, a hyphenated UUID.
        symbol: The quote's symbol, such as ``"BTCUSD"``.
        ask_price: The ask price.
        bid_price: The bid price.
        mark_price: The mark price.
        high_price: The high price.
        low_price: The low price.
        open_price: The open price.
        volume: The volume traded, fractional units included.
        updated_at: When the quote was made.
    """

    id: str | None = id_field()
    symbol: str | None = text_field()
    ask_price: Decimal | None = number_field()
    bid_price: Decimal | None = number_field()
    mark_price: Decimal | None = number_field()
    high_price: Decimal | None = number_field()
    low_price: Decimal | None = number_field()
    open_price: Decimal | None = number_field()
    volume: Decimal | None = number_field()
    updated_at: datetime | None = timestamp_field()


class CryptoHistoricalBar(Model):
    """One bar of a crypto pair's historicals. Its ``.raw`` is the data point as received.

    Attributes:
        begins_at: When the bar begins.
        open_price: The price at the bar's open.
        close_price: The price at the bar's close.
        high_price: The bar's highest price.
        low_price: The bar's lowest price.
        volume: The volume traded in the bar.
        session: The trading session of the bar.
        interpolated: Whether Robinhood filled the bar in.
        symbol: The symbol of the historicals the bar belongs to, such as ``"BTCUSD"``; it comes
            from the answer, not from the data point.
    """

    begins_at: datetime | None = timestamp_field()
    open_price: Decimal | None = number_field()
    close_price: Decimal | None = number_field()
    high_price: Decimal | None = number_field()
    low_price: Decimal | None = number_field()
    volume: Decimal | None = number_field()
    session: str | None = text_field()
    interpolated: bool | None = boolean_field()
    symbol: str | None = text_field()


class CryptoHistoricalSeries(Model):
    """The historicals answer as read, private: the methods return its bars.

    Attributes:
        symbol: The series' symbol.
        data_points: The series' bars, each read from one data point.
    """

    symbol: str | None = text_field()
    data_points: list[CryptoHistoricalBar] | None = model_list_field(CryptoHistoricalBar)


class CryptoPosition(Model):
    """One crypto holding.

    Attributes:
        id: The holding's id.
        account_id: The id of the crypto account that holds it.
        quantity: The quantity held.
        quantity_available: The quantity free to sell.
        quantity_held_for_buy: The quantity held for open buy orders.
        quantity_held_for_sell: The quantity held for open sell orders.
        currency: The currency held.
        created_at: When the holding was opened.
        updated_at: When the holding last changed.
    """

    id: str | None = text_field()
    account_id: str | None = text_field()
    quantity: Decimal | None = number_field()
    quantity_available: Decimal | None = number_field()
    quantity_held_for_buy: Decimal | None = number_field()
    quantity_held_for_sell: Decimal | None = number_field()
    currency: CryptoCurrency | None = model_field(CryptoCurrency)
    created_at: datetime | None = timestamp_field()
    updated_at: datetime | None = timestamp_field()


class CryptoOrderExecution(Model):
    """One element of a crypto order's ``executions`` list.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.

    Attributes:
        effective_price: Robinhood's ``effective_price`` value.
        fee_ratio: Robinhood's ``fee_ratio`` value.
        id: Robinhood's ``id`` value.
        notional: Robinhood's ``notional`` value.
        quantity: Robinhood's ``quantity`` value.
        timestamp: Robinhood's ``timestamp`` value.
    """

    effective_price: Decimal | None = number_field()
    fee_ratio: Decimal | None = number_field()
    id: str | None = text_field()
    notional: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    timestamp: datetime | None = timestamp_field()


class CryptoOrder(Model):
    """One crypto order, as Robinhood returns it when placed, read or cancelled.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Any other field of the answer is reachable through ``.raw``, such as ``fees``, which
    Robinhood sends as a list. These fields came back ``null`` in every live read, so they stay
    in ``.raw``: ``agent_display_name``, ``approval_id``, ``asset_trade_bonus``,
    ``display_estimated_price``, ``fee_tier_impact``, ``gain_loss``, ``initiator_id``,
    ``limit_price``, ``post_only``, ``quote_trade_bonus``, ``replaces_order_id``,
    ``settlement_currency_id``, ``stop_price`` and ``tax_lots_overview``.

    Attributes:
        id: The order's id, a hyphenated UUID.
        ref_id: The client reference id Robinhood holds for the order; for an order this
            library placed, the id it sent.
        account_id: The id of the crypto account the order is in.
        currency_pair_id: The id of the order's currency pair, a hyphenated UUID: a
            ``CryptoCurrencyPair``'s ``id``.
        side: The order's side: ``"buy"`` or ``"sell"``.
        type: The order's type: ``"market"`` or ``"limit"``.
        state: The order's state, such as ``"queued"`` or ``"filled"``.
        time_in_force: The order's time in force, such as ``"gtc"``.
        price: The order's price.
        quantity: The quantity ordered.
        cumulative_quantity: The quantity filled so far.
        created_at: When the order was placed.
        updated_at: When the order last changed.
        cancel_url: The URL Robinhood gives for cancelling the order. The library takes an order
            with a ``cancel_url`` as open, whatever its ``state``.
        average_price: The average price the order filled at.
        last_transaction_at: When the order last filled.
        canceled_at: Robinhood's ``canceled_at`` value.
        canceled_quantity: Robinhood's ``canceled_quantity`` value.
        currency_code: Robinhood's ``currency_code`` value.
        derived_state: Robinhood's ``derived_state`` value.
        entered_price: Robinhood's ``entered_price`` value.
        executions: Robinhood's ``executions`` value.
        funding_source_id: Robinhood's ``funding_source_id`` value.
        initiator_type: Robinhood's ``initiator_type`` value.
        is_quantity_variable: Robinhood's ``is_quantity_variable`` value.
        is_visible_to_user: Robinhood's ``is_visible_to_user`` value.
        net_rounded_estimated_notional: Robinhood's ``net_rounded_estimated_notional`` value.
        net_rounded_executed_notional: Robinhood's ``net_rounded_executed_notional`` value.
        placed_agent: Robinhood's ``placed_agent`` value.
        rounded_estimated_notional_with_estimated_fee: Robinhood's
            ``rounded_estimated_notional_with_estimated_fee`` value.
        rounded_executed_notional: Robinhood's ``rounded_executed_notional`` value.
        rounded_executed_notional_with_fee: Robinhood's ``rounded_executed_notional_with_fee``
            value.
        speculative: Robinhood's ``speculative`` value.
        state_group: Robinhood's ``state_group`` value.
        total_executed_notional: Robinhood's ``total_executed_notional`` value.
        monetization_model: Robinhood's ``monetization_model`` value.
    """

    id: str | None = id_field()
    ref_id: str | None = text_field()
    account_id: str | None = text_field()
    currency_pair_id: str | None = id_field()
    side: str | None = text_field()
    type: str | None = text_field()
    state: str | None = text_field()
    time_in_force: str | None = text_field()
    price: Decimal | None = number_field()
    quantity: Decimal | None = number_field()
    cumulative_quantity: Decimal | None = number_field()
    created_at: datetime | None = timestamp_field()
    updated_at: datetime | None = timestamp_field()
    cancel_url: str | None = text_field()
    average_price: Decimal | None = number_field()
    last_transaction_at: datetime | None = timestamp_field()
    canceled_at: datetime | None = timestamp_field()
    canceled_quantity: Decimal | None = number_field()
    currency_code: str | None = text_field()
    derived_state: str | None = text_field()
    entered_price: Decimal | None = number_field()
    executions: list[CryptoOrderExecution] | None = model_list_field(CryptoOrderExecution)
    funding_source_id: str | None = text_field()
    initiator_type: str | None = text_field()
    is_quantity_variable: bool | None = boolean_field()
    is_visible_to_user: bool | None = boolean_field()
    net_rounded_estimated_notional: Decimal | None = number_field()
    net_rounded_executed_notional: Decimal | None = number_field()
    placed_agent: str | None = text_field()
    rounded_estimated_notional_with_estimated_fee: Decimal | None = number_field()
    rounded_executed_notional: Decimal | None = number_field()
    rounded_executed_notional_with_fee: Decimal | None = number_field()
    speculative: bool | None = boolean_field()
    state_group: str | None = text_field()
    total_executed_notional: Decimal | None = number_field()
    monetization_model: str | None = text_field()
