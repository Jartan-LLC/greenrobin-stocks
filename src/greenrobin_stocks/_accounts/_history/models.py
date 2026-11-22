"""The portfolio history's response models: one series and its bars."""

import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    model_list_field,
    number_field,
    text_field,
    timestamp_field,
)


class PortfolioHistoricalBar(Model):
    """One data point of a portfolio history: the account's values over one interval.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends it empty.

    Attributes:
        begins_at: When the interval begins.
        open_equity: The equity at the interval's start.
        close_equity: The equity at the interval's end.
        adjusted_open_equity: The adjusted equity at the interval's start.
        adjusted_close_equity: The adjusted equity at the interval's end.
        open_market_value: The market value of the positions at the interval's start.
        close_market_value: The market value of the positions at the interval's end.
        net_return: The return over the interval.
        session: The trading session the interval falls in, such as ``"reg"``.
    """

    begins_at: datetime.datetime | None = timestamp_field()
    open_equity: Decimal | None = number_field()
    close_equity: Decimal | None = number_field()
    adjusted_open_equity: Decimal | None = number_field()
    adjusted_close_equity: Decimal | None = number_field()
    open_market_value: Decimal | None = number_field()
    close_market_value: Decimal | None = number_field()
    net_return: Decimal | None = number_field()
    session: str | None = text_field()


class PortfolioHistoricalSeries(Model):
    """The portfolio history of one account: its opening figures and its data points.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends it empty. The field names
    are those reported for this endpoint; no answer from it has confirmed them yet (GitHub
    issue 50).

    Attributes:
        interval: The length of each data point, as asked.
        span: How far back the history goes, as asked.
        bounds: Which hours the history covers, as asked.
        open_time: When the history begins.
        open_equity: The equity at the start of the history.
        adjusted_open_equity: The adjusted equity at the start of the history.
        previous_close_equity: The equity at the previous close.
        adjusted_previous_close_equity: The adjusted equity at the previous close.
        total_return: The return over the whole history.
        equity_historicals: The data points, in Robinhood's order.
    """

    interval: str | None = text_field()
    span: str | None = text_field()
    bounds: str | None = text_field()
    open_time: datetime.datetime | None = timestamp_field()
    open_equity: Decimal | None = number_field()
    adjusted_open_equity: Decimal | None = number_field()
    previous_close_equity: Decimal | None = number_field()
    adjusted_previous_close_equity: Decimal | None = number_field()
    total_return: Decimal | None = number_field()
    equity_historicals: list[PortfolioHistoricalBar] | None = model_list_field(
        PortfolioHistoricalBar
    )
