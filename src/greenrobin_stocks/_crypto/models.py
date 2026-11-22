"""The crypto models: the crypto account, currencies, pairs, quotes, bars, positions and orders."""

from datetime import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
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
        id: The crypto account's id, as text.
        user_id: The id of the user the account belongs to, as text.
        status: The account's status, as text, such as ``"active"``; no Robinhood reply seen
            so far confirms that value.
        status_reason_code: Why the account has its status, as text.
        apex_account_number: The account's number at the clearing firm, as text.
        rhs_account_number: The account's Robinhood Securities number, as text.
        created_at: When the account was opened, a timezone-aware timestamp.
        updated_at: When the account last changed, a timezone-aware timestamp.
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
        code: The currency's code, as text, such as ``"DOGE"`` or ``"USD"``.
        name: The currency's name, as text.
        type: The currency's type, as text, such as ``"cryptocurrency"`` or ``"fiat"``.
        increment: The smallest step of the currency, an exact ``Decimal``.
    """

    id: str | None = id_field()
    code: str | None = text_field()
    name: str | None = text_field()
    type: str | None = text_field()
    increment: Decimal | None = number_field()


class CurrencyPair(Model):
    """One crypto currency pair, such as DOGE quoted in USD, with its order increments.

    Attributes:
        id: The pair's id, a hyphenated UUID: the ``crypto_id`` other methods take.
        symbol: The pair's symbol, as text, such as ``"DOGE-USD"``.
        name: The pair's name, as text.
        tradability: Whether the pair can be traded, as text, such as ``"tradable"``.
        display_only: Whether the pair is only shown, not traded, a boolean.
        min_order_price_increment: The step an order's price must be a multiple of, an
            exact ``Decimal``.
        min_order_quantity_increment: The step an order's quantity must be a multiple of,
            an exact ``Decimal``.
        min_order_size: The pair's minimum order size as Robinhood reports it, an exact
            ``Decimal``.
        max_order_size: The pair's maximum order size as Robinhood reports it, an exact
            ``Decimal``.
        asset_currency: The currency traded, a ``CryptoCurrency``.
        quote_currency: The currency the pair is priced in, a ``CryptoCurrency``.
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


class CryptoQuote(Model):
    """A crypto pair's quote, with exact prices.

    Attributes:
        id: The pair's id, a hyphenated UUID.
        symbol: The quote's symbol, as text, such as ``"BTCUSD"``.
        ask_price: The ask price, an exact ``Decimal``.
        bid_price: The bid price, an exact ``Decimal``.
        mark_price: The mark price, an exact ``Decimal``.
        high_price: The high price, an exact ``Decimal``.
        low_price: The low price, an exact ``Decimal``.
        open_price: The open price, an exact ``Decimal``.
        volume: The volume traded, an exact ``Decimal``, fractional units included.
        updated_at: When the quote was made, a timezone-aware timestamp.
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
        begins_at: When the bar begins, a timezone-aware timestamp.
        open_price: The price at the bar's open, an exact ``Decimal``.
        close_price: The price at the bar's close, an exact ``Decimal``.
        high_price: The bar's highest price, an exact ``Decimal``.
        low_price: The bar's lowest price, an exact ``Decimal``.
        volume: The volume traded in the bar, an exact ``Decimal``.
        session: The trading session of the bar, as text.
        interpolated: Whether Robinhood filled the bar in, a boolean.
        symbol: The symbol of the historicals the bar belongs to, as text, such as
            ``"BTCUSD"``; it comes from the answer, not from the data point.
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
        symbol: The series' symbol, as text.
        data_points: The series' bars, each read from one data point.
    """

    symbol: str | None = text_field()
    data_points: list[CryptoHistoricalBar] | None = model_list_field(CryptoHistoricalBar)


class CryptoPosition(Model):
    """One crypto holding, with exact quantities.

    Attributes:
        id: The holding's id, as text.
        account_id: The id of the crypto account that holds it, as text.
        quantity: The quantity held, an exact ``Decimal``.
        quantity_available: The quantity free to sell, an exact ``Decimal``.
        quantity_held_for_buy: The quantity held for open buy orders, an exact ``Decimal``.
        quantity_held_for_sell: The quantity held for open sell orders, an exact
            ``Decimal``.
        currency: The currency held, a ``CryptoCurrency``.
        created_at: When the holding was opened, a timezone-aware timestamp.
        updated_at: When the holding last changed, a timezone-aware timestamp.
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


class CryptoOrder(Model):
    """One crypto order, as Robinhood returns it when placed, read or cancelled.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``;
    any other field of the answer is reachable through ``.raw``.

    Attributes:
        id: The order's id, as text.
        ref_id: The client reference id Robinhood holds for the order, as text; for an
            order this library placed, the id it sent.
        account_id: The id of the crypto account the order is in, as text.
        currency_pair_id: The id of the order's currency pair, as text: a
            ``CurrencyPair``'s ``id``.
        side: The order's side, as text: ``"buy"`` or ``"sell"``.
        type: The order's type, as text: ``"market"`` or ``"limit"``.
        state: The order's state, as text, such as ``"unconfirmed"`` or ``"filled"``.
        time_in_force: The order's time in force, as text, such as ``"gtc"``.
        price: The order's price, an exact ``Decimal``.
        quantity: The quantity ordered, an exact ``Decimal``.
        cumulative_quantity: The quantity filled so far, an exact ``Decimal``.
        created_at: When the order was placed, a timezone-aware timestamp.
        updated_at: When the order last changed, a timezone-aware timestamp.
        cancel_url: The URL Robinhood gives for cancelling the order, as text. The library
            takes an order with a ``cancel_url`` as open, whatever its ``state``; the URL is
            never used to build a request.
        average_price: The average price the order filled at, an exact ``Decimal``.
        fees: The fees the order cost, an exact ``Decimal``.
        last_transaction_at: When the order last filled, a timezone-aware timestamp.
    """

    id: str | None = text_field()
    ref_id: str | None = text_field()
    account_id: str | None = text_field()
    currency_pair_id: str | None = text_field()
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
    fees: Decimal | None = number_field()
    last_transaction_at: datetime | None = timestamp_field()
