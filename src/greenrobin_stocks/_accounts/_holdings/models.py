"""The holding model: one position with its instrument, market values and dividends."""

from decimal import Decimal

from greenrobin_stocks._models.base import Model, guaranteed, id_field, number_field, text_field

# The values a holding lacks. ``StockHolding``'s docstring and the holdings methods' each state
# them, so ``help()`` on each shows the rule whole; a test holds each to this text.
ABSENT_VALUES = """\
An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one with no
symbol or one whose quote names another instrument, as when another stock takes a
delisted stock's ticker. A holding whose quote has no trade price or no instrument id, or
whose quote Robinhood reports unknown, lacks the same values but ``pe_ratio``.
``percentage`` is absent from every holding of an account whose ``cash``,
``uncleared_deposits`` or portfolio ``equity`` is absent, or whose total equity less cash
is ``0``. ``percent_change`` is absent from a holding whose ``average_buy_price`` is
``0``, and ``intraday_percent_change`` from one whose average price paid today is ``0``.
Sums, differences and products are exact; ``percent_change``, ``intraday_percent_change``
and ``percentage`` are rounded to 28 significant digits."""


class StockHolding(Model):
    """One holding of one account: a position joined with its instrument and market data.

    The library computes it from the position, its instrument, its quote and fundamentals,
    and its own account's portfolio and cash. Its ``.raw`` holds the values under the field
    names below, numbers as written decimal strings, with no key for an absent value. Every
    field but ``account_number`` and ``id``, which the library always sets, may be ``None``.

    An inactive holding has no ``price``, ``equity``, ``equity_change``, ``percent_change``,
    ``intraday_percent_change``, ``percentage`` or ``pe_ratio``, and neither has one with no
    symbol or one whose quote names another instrument, as when another stock takes a
    delisted stock's ticker. A holding whose quote has no trade price or no instrument id, or
    whose quote Robinhood reports unknown, lacks the same values but ``pe_ratio``.
    ``percentage`` is absent from every holding of an account whose ``cash``,
    ``uncleared_deposits`` or portfolio ``equity`` is absent, or whose total equity less cash
    is ``0``. ``percent_change`` is absent from a holding whose ``average_buy_price`` is
    ``0``, and ``intraday_percent_change`` from one whose average price paid today is ``0``.
    Sums, differences and products are exact; ``percent_change``, ``intraday_percent_change``
    and ``percentage`` are rounded to 28 significant digits.

    Attributes:
        symbol: The stock's ticker, as the position or its instrument gives it; ``None``
            when neither gives one that is non-blank and comma-free, and the holding is
            then keyed by its instrument id.
        account_number: The number of the account the holding belongs to, as the
            account's record gives it.
        instrument_state: The instrument's state, such as ``"active"`` or ``"unlisted"``;
            ``"inactive"`` for a delisted stock, and for a holding whose instrument Robinhood
            doesn't return, which the library writes itself and which then has no ``name``
            or ``type``.
        name: The instrument's short name, else its full name.
        type: The instrument's kind, such as ``"stock"``.
        id: The instrument's id, lower-cased: the key of a holding keyed by its id.
        quantity: The shares held.
        average_buy_price: The average price paid per share.
        price: The latest price, by ``get_latest_price``'s rule with its defaults: the last
            trade, unless the quote's times show a non-regular-hours trade is later; with no
            last trade, the non-regular-hours trade; and only when the quote has neither,
            ``last_extended_hours_trade_price``, which carries no time.
        equity: The holding's value: ``quantity`` times ``price``.
        equity_change: The gain or loss: ``equity`` less ``quantity`` times
            ``average_buy_price``.
        percent_change: The price change against ``average_buy_price``, in percent.
        intraday_percent_change: The price change against the average price paid today,
            in percent.
        percentage: The holding's ``equity`` as a percentage of its account's total equity
            less cash. Total equity is the larger of the portfolio's ``equity`` and
            ``extended_hours_equity``; cash is the account's ``cash`` plus its
            ``uncleared_deposits``.
        pe_ratio: The price-to-earnings ratio, from the fundamentals.
        dividend_rate: The rate of the stock's first dividend in its account, in the order
            Robinhood lists the account's dividends, whatever its state.
        first_dividend_amount: The amount of that same dividend: one dividend's amount, not
            a total, which is ``amount_paid_to_date``. "First" is by the order Robinhood lists
            the account's dividends in, which Robinhood doesn't guarantee, so the first isn't
            always the latest.
        amount_paid_to_date: The exact sum of the stock's paid and reinvested dividends
            in its account.
    """

    symbol: str | None = text_field()
    account_number: str = guaranteed(text_field())
    instrument_state: str | None = text_field()
    name: str | None = text_field()
    type: str | None = text_field()
    id: str = guaranteed(id_field())
    quantity: Decimal | None = number_field()
    average_buy_price: Decimal | None = number_field()
    price: Decimal | None = number_field()
    equity: Decimal | None = number_field()
    equity_change: Decimal | None = number_field()
    percent_change: Decimal | None = number_field()
    intraday_percent_change: Decimal | None = number_field()
    percentage: Decimal | None = number_field()
    pe_ratio: Decimal | None = number_field()
    dividend_rate: Decimal | None = number_field()
    first_dividend_amount: Decimal | None = number_field()
    amount_paid_to_date: Decimal | None = number_field()
