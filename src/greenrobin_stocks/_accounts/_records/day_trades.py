"""One account's recent day trades as response models, and the routine that reads them."""

from greenrobin_stocks._accounts._records.urls import day_trades_url
from greenrobin_stocks._accounts._selection import listed_account_number
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import Model, build, model_list_field, text_field
from greenrobin_stocks._request import request


class DayTrade(Model):
    """One recent day trade, as Robinhood's day-trade record lists it.

    It declares no field; read its data from ``.raw``.
    """


class DayTradeHistory(Model):
    """One account's recent day trades, stocks and options apart.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string.

    Attributes:
        account_number: The number of the account the day trades are in.
        equity_day_trades: The recent stock day trades, in Robinhood's order.
        option_day_trades: The recent option day trades, in Robinhood's order.
    """

    account_number: str | None = text_field()
    equity_day_trades: list[DayTrade] | None = model_list_field(DayTrade)
    option_day_trades: list[DayTrade] | None = model_list_field(DayTrade)


def read_day_trades(state: ClientState, account_number: str | None) -> Routine[DayTradeHistory]:
    """Read one account's recent day trades: the one given, or the default account.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default; checked before
            anything is sent.

    Returns:
        The account's recent day trades, from one request after the account is resolved.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent; or
            it isn't one of the listed accounts, or matches two of them only when letter
            case is ignored, with no day-trade request sent.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default; no day-trade request is sent.
        UnexpectedResponseError: A page of the account listing isn't a page of results,
            or links off Robinhood's hosts; no day-trade request is sent.
        UnreadableFieldError: The record holds a value its model can't read, or the listing
            can't be read, as ``listed_account_number`` raises it.
    """
    number = yield from listed_account_number(state, account_number)
    record = yield from request(state, "GET", day_trades_url(number))
    return build(DayTradeHistory, record)
