"""The company reads' response models, nested models before the models naming them.

Dates and timestamps are annotated through ``dt``, a name no field shadows: the payload
keys ``date`` and ``datetime`` are fields here.
"""

import datetime as dt
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, cast

from greenrobin_stocks._market_data._lookups import check_instrument_id
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    converted_field,
    count_field,
    date_field,
    id_field,
    model_field,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class Fundamentals(Model):
    """A stock's fundamentals: its day's prices and volume, ratios, dividend and company facts.

    ``symbol`` reads the symbol asked for: Robinhood's record doesn't carry it, so ``.raw``
    doesn't hold it. Every field is ``None`` when Robinhood leaves it out, sends ``null``
    or sends ``""``. Fields not listed here stay reachable through ``.raw``.

    Attributes:
        open: The day's opening price.
        high: The day's high.
        low: The day's low.
        volume: The day's volume, in shares.
        overnight_volume: The overnight session's volume, in shares.
        average_volume: The average daily volume.
        average_volume_2_weeks: The average daily volume over two weeks.
        average_volume_30_days: The average daily volume over 30 days.
        high_52_weeks: The 52-week high.
        high_52_weeks_date: The day of the 52-week high.
        low_52_weeks: The 52-week low.
        low_52_weeks_date: The day of the 52-week low.
        dividend_yield: The dividend yield, in percent.
        float: The number of shares in public hands.
        market_cap: The market capitalization, in dollars.
        pb_ratio: The price-to-book ratio.
        pe_ratio: The price-to-earnings ratio.
        shares_outstanding: The number of shares outstanding.
        dividend_per_share: The latest dividend per share.
        market_date: The trading day the figures are for.
        payable_date: The day the latest dividend is paid.
        ex_dividend_date: The latest ex-dividend day.
        record_date: The latest dividend's record day.
        num_employees: The number of employees.
        year_founded: The year the company was founded.
        instrument: The URL of the stock's instrument.
        description: The company's description.
        ceo: The chief executive's name.
        headquarters_city: The city of the headquarters.
        headquarters_state: The state of the headquarters.
        sector: The sector.
        industry: The industry.
        bounds: The trading hours the figures cover, such as ``"regular"``.
        distribution_frequency: How often a dividend is paid.
        financial_status_indicator: The listing's financial status code.
        financial_status_description: What the financial status code means.
    """

    open: Decimal | None = number_field()
    high: Decimal | None = number_field()
    low: Decimal | None = number_field()
    volume: int | None = count_field()
    overnight_volume: int | None = count_field()
    average_volume: Decimal | None = number_field()
    average_volume_2_weeks: Decimal | None = number_field()
    average_volume_30_days: Decimal | None = number_field()
    high_52_weeks: Decimal | None = number_field()
    high_52_weeks_date: dt.date | None = date_field()
    low_52_weeks: Decimal | None = number_field()
    low_52_weeks_date: dt.date | None = date_field()
    dividend_yield: Decimal | None = number_field()
    float: Decimal | None = number_field()
    market_cap: Decimal | None = number_field()
    pb_ratio: Decimal | None = number_field()
    pe_ratio: Decimal | None = number_field()
    shares_outstanding: Decimal | None = number_field()
    dividend_per_share: Decimal | None = number_field()
    market_date: dt.date | None = date_field()
    payable_date: dt.date | None = date_field()
    ex_dividend_date: dt.date | None = date_field()
    record_date: dt.date | None = date_field()
    num_employees: int | None = count_field()
    year_founded: int | None = count_field()
    instrument: str | None = text_field()
    description: str | None = text_field()
    ceo: str | None = text_field()
    headquarters_city: str | None = text_field()
    headquarters_state: str | None = text_field()
    sector: str | None = text_field()
    industry: str | None = text_field()
    bounds: str | None = text_field()
    distribution_frequency: str | None = text_field()
    financial_status_indicator: str | None = text_field()
    financial_status_description: str | None = text_field()

    @property
    def symbol(self) -> str:
        """The symbol asked for, trimmed and upper-cased; not part of ``.raw``.

        Raises:
            AttributeError: The model wasn't built by a client method, which sets it.
        """
        symbol = vars(self).get("_asked_symbol")
        if symbol is None:
            msg = "Fundamentals.symbol is set only on a model a client method returns"
            raise AttributeError(msg)
        return cast("str", symbol)


def fundamentals_with_symbol(payload: Mapping[str, Any], symbol: str) -> Fundamentals:
    """Build ``Fundamentals`` from ``payload``, its ``symbol`` reading ``symbol``.

    ``.raw`` stays ``payload``, unchanged: the symbol is set on the model beside it, as the
    model base sets its own attributes.

    Example:
        >>> from greenrobin_stocks._market_data._company.models import fundamentals_with_symbol
        >>> payload = {"pe_ratio": "12.5"}
        >>> record = fundamentals_with_symbol(payload, "AAPL")
        >>> (record.symbol, record.pe_ratio, record.raw is payload)
        ('AAPL', Decimal('12.5'), True)

    Args:
        payload: A fundamentals record as Robinhood sent it.
        symbol: The symbol the record answers.

    Returns:
        The model.

    Raises:
        UnreadableFieldError: A field's value can't be read as its kind.
    """
    model = build(Fundamentals, payload)
    object.__setattr__(model, "_asked_symbol", symbol)
    return model


class StockHistoricalBar(Model):
    """One bar of a stock's price history: its prices and volume over one interval.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        begins_at: When the interval begins.
        open_price: The price at the interval's start.
        close_price: The price at the interval's end.
        high_price: The interval's high.
        low_price: The interval's low.
        volume: The interval's volume, in shares.
        session: The trading session the interval is in.
        interpolated: Whether Robinhood filled the bar in for an interval with no trade.
    """

    begins_at: dt.datetime | None = timestamp_field()
    open_price: Decimal | None = number_field()
    close_price: Decimal | None = number_field()
    high_price: Decimal | None = number_field()
    low_price: Decimal | None = number_field()
    volume: int | None = count_field()
    session: str | None = text_field()
    interpolated: bool | None = boolean_field()


class StockHistoricalSeries(Model):
    """One stock's price history: its bars over the span asked, one per interval.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        symbol: The ticker.
        interval: The length of each bar, such as ``"hour"``.
        span: The period the bars cover, such as ``"week"``.
        bounds: The trading hours the bars cover, such as ``"regular"``.
        instrument: The URL of the stock's instrument.
        quote: The URL of the stock's quote.
        InstrumentID: The stock's instrument id. It keeps Robinhood's key as its name, since
            every model field is named as its payload key.
        historicals: The bars, oldest first; ``[]`` when Robinhood sends no bars, ``None`` when
            it leaves the field out or sends ``null``.
    """

    symbol: str | None = text_field()
    interval: str | None = text_field()
    span: str | None = text_field()
    bounds: str | None = text_field()
    instrument: str | None = text_field()
    quote: str | None = text_field()
    InstrumentID: str | None = id_field()
    historicals: list[StockHistoricalBar] | None = model_list_field(StockHistoricalBar)


class RatingSummary(Model):
    """The count of analysts' ratings of a stock by kind, and their price targets.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        num_buy_ratings: The number of buy ratings.
        num_hold_ratings: The number of hold ratings.
        num_sell_ratings: The number of sell ratings.
        high_price_target: The highest price target.
        low_price_target: The lowest price target.
        mean_price_target: The mean price target.
    """

    num_buy_ratings: int | None = count_field()
    num_hold_ratings: int | None = count_field()
    num_sell_ratings: int | None = count_field()
    high_price_target: Decimal | None = number_field()
    low_price_target: Decimal | None = number_field()
    mean_price_target: Decimal | None = number_field()


class Rating(Model):
    """One analyst's rating of a stock.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        published_at: When the rating was published.
        type: The rating, such as ``"buy"``, ``"hold"`` or ``"sell"``.
        text: The analyst's reasoning, as text.
    """

    published_at: dt.datetime | None = timestamp_field()
    type: str | None = text_field()
    text: str | None = text_field()


class RatingOverview(Model):
    """A stock's analyst ratings: their summary and each rating.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        summary: The counts by kind and the price targets.
        ratings: Each rating; ``[]`` when Robinhood sends no ratings, ``None`` when it leaves
            the field out or sends ``null``.
        instrument_id: The stock's instrument id.
        ratings_published_at: When the ratings were last published.
    """

    summary: RatingSummary | None = model_field(RatingSummary)
    ratings: list[Rating] | None = model_list_field(Rating)
    instrument_id: str | None = id_field()
    ratings_published_at: dt.datetime | None = timestamp_field()


class OptionEvent(Model):
    """An event on an option position of a stock, such as an exercise, assignment or expiry.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``, among them
    ``cash_component`` and ``equity_components``, whose shape isn't known.

    Attributes:
        id: The event's id.
        chain_id: The id of the option chain.
        account: The URL of the account the position is in.
        option: The URL of the option.
        position: The URL of the option position.
        type: The kind of event, such as ``"expiration"``.
        state: The event's state, such as ``"confirmed"``.
        direction: Whether the event debits or credits the account.
        quantity: The number of contracts.
        total_cash_amount: The cash the event moves.
        underlying_price: The stock's price the event used.
        event_date: The day of the event.
        created_at: When Robinhood recorded the event.
        updated_at: When the event last changed.
    """

    id: str | None = id_field()
    chain_id: str | None = id_field()
    account: str | None = text_field()
    option: str | None = text_field()
    position: str | None = text_field()
    type: str | None = text_field()
    state: str | None = text_field()
    direction: str | None = text_field()
    quantity: Decimal | None = number_field()
    total_cash_amount: Decimal | None = number_field()
    underlying_price: Decimal | None = number_field()
    event_date: dt.date | None = date_field()
    created_at: dt.datetime | None = timestamp_field()
    updated_at: dt.datetime | None = timestamp_field()


class EarningsEps(Model):
    """A quarter's earnings per share: the estimate, and the result once reported.

    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        estimate: The analysts' estimate.
        actual: The reported figure; ``None`` before the report.
    """

    estimate: Decimal | None = number_field()
    actual: Decimal | None = number_field()


class EarningsReport(Model):
    """When a quarter's earnings are, or were, reported.

    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        date: The day of the report.
        time: When the report is published.
        timing: Whether the report comes before or after the trading session.
        verified: Whether the day is confirmed.
    """

    date: dt.date | None = date_field()
    time: dt.datetime | None = timestamp_field()
    timing: str | None = text_field()
    verified: bool | None = boolean_field()


class EarningsCall(Model):
    """A quarter's earnings call.

    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        datetime: When the call is held.
        broadcast_url: The URL of the live broadcast.
        replay_url: The URL of the recording.
    """

    datetime: dt.datetime | None = timestamp_field()
    broadcast_url: str | None = text_field()
    replay_url: str | None = text_field()


class Earnings(Model):
    """A stock's earnings for one quarter: earnings per share, the report and the call.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        symbol: The ticker.
        instrument: The URL of the stock's instrument.
        year: The fiscal year.
        quarter: The fiscal quarter, 1 to 4.
        eps: The earnings per share.
        report: When the earnings are reported.
        call: The earnings call.
    """

    symbol: str | None = text_field()
    instrument: str | None = text_field()
    year: int | None = count_field()
    quarter: int | None = count_field()
    eps: EarningsEps | None = model_field(EarningsEps)
    report: EarningsReport | None = model_field(EarningsReport)
    call: EarningsCall | None = model_field(EarningsCall)


def _instrument_ids(value: object) -> list[str]:
    if not isinstance(value, list):
        msg = "expected a list"
        raise TypeError(msg)
    ids = cast("list[object]", value)
    for item in ids:
        check_instrument_id(item, argument="related_instruments")
    return cast("list[str]", ids)


class NewsArticle(Model):
    """A news article about a stock.

    Every field is ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``.
    Fields not listed here stay reachable through ``.raw``.

    Attributes:
        uuid: The article's id.
        title: The headline.
        source: The publisher.
        author: The author.
        summary: A summary of the article.
        preview_text: The article's first lines.
        api_source: The feed Robinhood took the article from.
        url: The article's URL.
        relay_url: The URL Robinhood links to.
        preview_image_url: The URL of the preview image.
        currency_id: The id Robinhood gives the article's currency, as sent.
        num_clicks: How many times the article was opened.
        published_at: When the article was published.
        updated_at: When the article was last changed.
        related_instruments: The ids of the instruments the article is about, as sent.
    """

    uuid: str | None = id_field()
    title: str | None = text_field()
    source: str | None = text_field()
    author: str | None = text_field()
    summary: str | None = text_field()
    preview_text: str | None = text_field()
    api_source: str | None = text_field()
    url: str | None = text_field()
    relay_url: str | None = text_field()
    preview_image_url: str | None = text_field()
    currency_id: str | None = text_field()
    num_clicks: int | None = count_field()
    published_at: dt.datetime | None = timestamp_field()
    updated_at: dt.datetime | None = timestamp_field()
    related_instruments: list[str] | None = converted_field(_instrument_ids)


class Split(Model):
    """A stock split: the day it took effect and its ratio.

    A split's ratio is ``multiplier`` new shares for ``divisor`` old ones. Every field is
    ``None`` when Robinhood leaves it out, sends ``null`` or sends ``""``. Fields not
    listed here stay reachable through ``.raw``.

    Attributes:
        url: The split's URL.
        instrument: The URL of the stock's instrument.
        execution_date: The day the split took effect.
        multiplier: The number of shares after the split.
        divisor: The number of shares before the split.
    """

    url: str | None = text_field()
    instrument: str | None = text_field()
    execution_date: dt.date | None = date_field()
    multiplier: Decimal | None = number_field()
    divisor: Decimal | None = number_field()
