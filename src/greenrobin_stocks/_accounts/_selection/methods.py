"""The account-selection methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

from greenrobin_stocks._accounts._selection.models import Account, Portfolio
from greenrobin_stocks._accounts._selection.operations import (
    list_accounts,
    read_account,
    read_portfolio,
    resolve_account_number,
)
from greenrobin_stocks._accounts._selection.rules import default_account
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login


def _account_profile(state: ClientState, account_number: str | None) -> Routine[Account]:
    # Not resolve_account, which refuses an account with no number or URL: a profile read
    # returns the account as Robinhood sends it.
    if account_number is None:
        return default_account((yield from list_accounts(state)))
    return (yield from read_account(state, account_number))


def _portfolio_profile(state: ClientState, account_number: str | None) -> Routine[Portfolio]:
    number = yield from resolve_account_number(state, account_number)
    return (yield from read_portfolio(state, number))


class SyncMethods(SyncCore):
    """The account listing and the default account on ``Client``."""

    @requires_login
    def get_all_accounts(self) -> list[Account]:
        """Read every account Robinhood lists for the login, reading every page.

        The list holds every account Robinhood lists, of every type, in Robinhood's order
        and unfiltered: several individual accounts, IRAs and deactivated accounts
        included. ``brokerage_account_type`` tells the types apart.

        Returns:
            Every listed account; ``[]`` when Robinhood lists none.

        Raises:
            UnreadableFieldError: An account holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(list_accounts(self._state))

    @requires_login
    def load_account_profile(self, *, account_number: str | None = None) -> Account:
        """Read the account a call acts on: the default account, or the one asked for.

        With no ``account_number``, the call returns the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it returns that account. The listing is read again on
        every call: nothing is remembered.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; nothing more is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: An account holds a value its model can't read.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(_account_profile(self._state, account_number))

    @requires_login
    def load_portfolio_profile(self, *, account_number: str | None = None) -> Portfolio:
        """Read the portfolio profile of the default account, or of the one asked for.

        With no ``account_number``, the call returns the portfolio of the account Robinhood
        marks as the default, wherever it is listed, and raises ``DefaultAccountError``
        when none or several are marked. With one, it returns that account's portfolio. The
        listing is read again on every call: nothing is remembered.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's portfolio.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no portfolio request is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: An account or the portfolio holds a value its model can't
                read.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(_portfolio_profile(self._state, account_number))


class AsyncMethods(AsyncCore):
    """The account listing and the default account on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_accounts(self) -> list[Account]:
        """Read every account Robinhood lists for the login, reading every page.

        The list holds every account Robinhood lists, of every type, in Robinhood's order
        and unfiltered: several individual accounts, IRAs and deactivated accounts
        included. ``brokerage_account_type`` tells the types apart.

        Returns:
            Every listed account; ``[]`` when Robinhood lists none.

        Raises:
            UnreadableFieldError: An account holds a value its model can't read.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; no partial list is returned.
            RequestFailedError: A page's request failed; no partial list is returned.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(list_accounts(self._state))

    @requires_login
    async def load_account_profile(self, *, account_number: str | None = None) -> Account:
        """Read the account a call acts on: the default account, or the one asked for.

        With no ``account_number``, the call returns the account Robinhood marks as the
        default, wherever it is listed, and raises ``DefaultAccountError`` when none or
        several are marked. With one, it returns that account. The listing is read again on
        every call: nothing is remembered.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; nothing more is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: An account holds a value its model can't read.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(_account_profile(self._state, account_number))

    @requires_login
    async def load_portfolio_profile(self, *, account_number: str | None = None) -> Portfolio:
        """Read the portfolio profile of the default account, or of the one asked for.

        With no ``account_number``, the call returns the portfolio of the account Robinhood
        marks as the default, wherever it is listed, and raises ``DefaultAccountError``
        when none or several are marked. With one, it returns that account's portfolio. The
        listing is read again on every call: nothing is remembered.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's portfolio.

        Raises:
            DefaultAccountError: Without ``account_number``, none or several accounts are
                marked as the default; no portfolio request is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits only; nothing is
                sent.
            UnreadableFieldError: An account or the portfolio holds a value its model can't
                read.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(_portfolio_profile(self._state, account_number))
