"""One account's recent day trades as response models, and the routine that reads them.

It also holds the method of both clients that reads the day trades.
"""

from greenrobin_stocks._accounts._records.urls import day_trades_url
from greenrobin_stocks._accounts._selection import (
    account_of_read,
    check_account_number,
    read_accounts_asked,
)
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._models.base import (
    Model,
    build,
    guaranteed,
    model_list_field,
    text_field,
)
from greenrobin_stocks._request import request


class DayTrade(Model):
    """One recent day trade, as Robinhood's day-trade record lists it.

    It declares no field; read its data from ``.raw``.
    """


class DayTradeHistory(Model):
    """One account's recent day trades, stocks and options apart.

    It declares the fields below; every other key is in ``.raw``. Every field but
    ``account_number``, which the read checks names the account read, may be ``None`` when
    Robinhood leaves it out, sends it null or sends an empty string.

    Attributes:
        account_number: The number of the account the day trades are in.
        equity_day_trades: The recent stock day trades, in Robinhood's order.
        option_day_trades: The recent option day trades, in Robinhood's order.
    """

    account_number: str = guaranteed(text_field())
    equity_day_trades: list[DayTrade] | None = model_list_field(DayTrade)
    option_day_trades: list[DayTrade] | None = model_list_field(DayTrade)


def read_day_trades(state: ClientState, account_number: str | None) -> Routine[DayTradeHistory]:
    """Read one account's recent day trades: the one given, or the default account.

    Args:
        state: The client's state.
        account_number: The account's number, or ``None`` for the default; checked before
            anything is sent.

    Returns:
        The account's recent day trades, from one request after the account is resolved, once
        the record is checked to be of that account.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, with nothing sent; or
            it isn't one of the listed accounts, or matches two of them only when letter
            case is ignored, with no day-trade request sent.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default; no day-trade request is sent.
        UnexpectedResponseError: A page of the account listing isn't a page of results,
            or links off Robinhood's hosts, with no day-trade request sent; or the record is
            of another account than the one read, or names none.
        UnreadableFieldError: The record holds a value its model can't read, or the listing
            can't be read, as ``read_accounts_asked`` raises it.
    """
    accounts = yield from read_accounts_asked(
        state, None if account_number is None else check_account_number(account_number)
    )
    url = day_trades_url(accounts.asked[0])
    record = yield from request(state, "GET", url)
    history = build(DayTradeHistory, record)
    account_of_read(
        history.account_number,
        accounts.listed,
        accounts.asked,
        record="the day-trade record",
        url=url,
        body=record,
    )
    return history


class SyncMethods(SyncCore):
    """The day-trade method on ``Client``."""

    @requires_login
    def get_day_trades(self, *, account_number: str | None = None) -> DayTradeHistory:
        """Read one account's recent day trades, stocks and options apart.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's recent day trades.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: The day-trade record holds a value its model can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` other than ``true``, ``false``, ``null`` or ``""``, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or the day-trade record is of another account
                than the one read, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_day_trades(self._state, account_number))


class AsyncMethods(AsyncCore):
    """The day-trade method on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_day_trades(self, *, account_number: str | None = None) -> DayTradeHistory:
        """Read one account's recent day trades, stocks and options apart.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's recent day trades.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: The day-trade record holds a value its model can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` other than ``true``, ``false``, ``null`` or ``""``, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or the day-trade record is of another account
                than the one read, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_day_trades(self._state, account_number))
