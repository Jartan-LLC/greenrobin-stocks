"""The markets' response models; nested models are defined before the models naming them."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    date_field,
    model_field,
    number_field,
    text_field,
    timestamp_field,
)


class Market(Model):
    """A market Robinhood lists: an exchange or venue, by its MIC.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        url: The market's URL.
        todays_hours: The URL of the market's hours today.
        mic: The market identifier code (ISO 10383), such as ``"XNYS"``.
        operating_mic: The MIC of the market's operator.
        acronym: The market's acronym, such as ``"NYSE"``.
        name: The market's name.
        city: The city it is in.
        country: The country it is in.
        timezone: Its time zone, such as ``"US/Eastern"``.
        website: Its website.
    """

    url: str | None = text_field()
    todays_hours: str | None = text_field()
    mic: str | None = text_field()
    operating_mic: str | None = text_field()
    acronym: str | None = text_field()
    name: str | None = text_field()
    city: str | None = text_field()
    country: str | None = text_field()
    timezone: str | None = text_field()
    website: str | None = text_field()


class IndexOptionsExtendedHours(Model):
    """The extended trading sessions of index options on a market day.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        curb_opens_at: When the curb session opens.
        curb_closes_at: When the curb session closes.
        overnight_opens_at: When the overnight session opens.
        overnight_closes_at: When the overnight session closes.
    """

    curb_opens_at: datetime.datetime | None = timestamp_field()
    curb_closes_at: datetime.datetime | None = timestamp_field()
    overnight_opens_at: datetime.datetime | None = timestamp_field()
    overnight_closes_at: datetime.datetime | None = timestamp_field()


class EquityOptionsExtendedHours(Model):
    """The extended trading sessions of equity options on a market day.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        pre_market_opens_at: When the pre-market session opens.
        pre_market_closes_at: When the pre-market session closes.
        curb_opens_at: When the curb session opens.
        curb_closes_at: When the curb session closes.
    """

    pre_market_opens_at: datetime.datetime | None = timestamp_field()
    pre_market_closes_at: datetime.datetime | None = timestamp_field()
    curb_opens_at: datetime.datetime | None = timestamp_field()
    curb_closes_at: datetime.datetime | None = timestamp_field()


class MarketHours(Model):
    """A market's hours on one day: whether it opens, and when each session opens and closes.

    On a day the market is closed, the times read ``None``. Every field is ``None`` when
    Robinhood leaves it out, sends ``null`` or sends ``""``. Fields not listed here stay
    reachable through ``.raw``.

    Attributes:
        date: The day.
        is_open: Whether the market opens that day.
        opens_at: When regular trading opens.
        closes_at: When regular trading closes.
        late_option_closes_at: When late option trading closes.
        extended_opens_at: When extended-hours trading opens.
        extended_closes_at: When extended-hours trading closes.
        all_day_opens_at: When all-day trading opens.
        all_day_closes_at: When all-day trading closes.
        index_option_0dte_closes_at: When trading in index options expiring that day closes.
        index_option_non_0dte_closes_at: When trading in other index options closes.
        fx_opens_at: When currency trading opens.
        fx_closes_at: When currency trading closes.
        fx_is_open: Whether currency trading opens that day.
        fx_is_open_holiday_inclusive: Whether currency trading opens, holidays counted.
        fx_is_open_weekend_inclusive: Whether currency trading opens, weekends counted.
        is_twenty_four_seven_open: Whether round-the-clock trading opens that day.
        twenty_four_seven_opens_at: When round-the-clock trading opens.
        twenty_four_seven_closes_at: When round-the-clock trading closes.
        previous_open_hours: The URL of the hours of the previous day the market opened.
        next_open_hours: The URL of the hours of the next day the market opens.
        previous_twenty_four_seven_market_hours: The URL of the previous round-the-clock
            day's hours.
        next_twenty_four_seven_market_hours: The URL of the next round-the-clock day's
            hours.
        index_options_extended_hours: The index options' extended sessions.
        equity_options_extended_hours: The equity options' extended sessions.
        fx_next_open_hours: Robinhood's ``fx_next_open_hours`` value, a timezone-aware timestamp.
    """

    date: datetime.date | None = date_field()
    is_open: bool | None = boolean_field()
    opens_at: datetime.datetime | None = timestamp_field()
    closes_at: datetime.datetime | None = timestamp_field()
    late_option_closes_at: datetime.datetime | None = timestamp_field()
    extended_opens_at: datetime.datetime | None = timestamp_field()
    extended_closes_at: datetime.datetime | None = timestamp_field()
    all_day_opens_at: datetime.datetime | None = timestamp_field()
    all_day_closes_at: datetime.datetime | None = timestamp_field()
    index_option_0dte_closes_at: datetime.datetime | None = timestamp_field()
    index_option_non_0dte_closes_at: datetime.datetime | None = timestamp_field()
    fx_opens_at: datetime.datetime | None = timestamp_field()
    fx_closes_at: datetime.datetime | None = timestamp_field()
    fx_is_open: bool | None = boolean_field()
    fx_is_open_holiday_inclusive: bool | None = boolean_field()
    fx_is_open_weekend_inclusive: bool | None = boolean_field()
    is_twenty_four_seven_open: bool | None = boolean_field()
    twenty_four_seven_opens_at: datetime.datetime | None = timestamp_field()
    twenty_four_seven_closes_at: datetime.datetime | None = timestamp_field()
    previous_open_hours: str | None = text_field()
    next_open_hours: str | None = text_field()
    previous_twenty_four_seven_market_hours: str | None = text_field()
    next_twenty_four_seven_market_hours: str | None = text_field()
    index_options_extended_hours: IndexOptionsExtendedHours | None = model_field(
        IndexOptionsExtendedHours
    )
    equity_options_extended_hours: EquityOptionsExtendedHours | None = model_field(
        EquityOptionsExtendedHours
    )
    fx_next_open_hours: datetime.datetime | None = timestamp_field()


class MoverPriceMovement(Model):
    """How far an S&P 500 mover's price moved in regular trading.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        market_hours_last_movement_pct: The move, in percent; negative for a fall.
        market_hours_last_price: The last regular-hours price.
    """

    market_hours_last_movement_pct: Decimal | None = number_field()
    market_hours_last_price: Decimal | None = number_field()


class Mover(Model):
    """A stock among the S&P 500's biggest movers in one direction.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        instrument_url: The URL of the stock's instrument.
        symbol: The ticker.
        description: Robinhood's description of the company.
        updated_at: When the movement was last updated.
        price_movement: The movement and the last price.
    """

    instrument_url: str | None = text_field()
    symbol: str | None = text_field()
    description: str | None = text_field()
    updated_at: datetime.datetime | None = timestamp_field()
    price_movement: MoverPriceMovement | None = model_field(MoverPriceMovement)
