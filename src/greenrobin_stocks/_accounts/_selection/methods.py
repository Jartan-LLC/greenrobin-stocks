"""The account-selection methods of ``Client`` and ``AsyncClient``.

Each is a thin pair over one routine.
"""

from greenrobin_stocks._accounts._selection.models import Account, Portfolio
from greenrobin_stocks._accounts._selection.operations import (
    choose_account,
    list_accounts,
    portfolio_profile,
)
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login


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
        several are marked. With one, it returns that account. Without one, only each listed
        account's ``is_default`` and the default account are read, so another account
        holding a value its model can't read doesn't fail the call. The listing is read
        again on every call: nothing is remembered.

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
            UnreadableFieldError: The account returned holds a value its model can't read
                or, without ``account_number``, a listed entry isn't a JSON object or its
                ``is_default`` is neither ``true``, ``false``, null, ``""`` nor absent.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(choose_account(self._state, account_number))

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
            UnreadableFieldError: The portfolio or, without ``account_number``, the default
                account holds a value its model can't read, the default account has no number
                or one that isn't ASCII letters and digits, or a listed entry isn't a JSON
                object or its ``is_default`` is neither ``true``, ``false``, null, ``""`` nor
                absent.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return self._run(portfolio_profile(self._state, account_number))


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
        several are marked. With one, it returns that account. Without one, only each listed
        account's ``is_default`` and the default account are read, so another account
        holding a value its model can't read doesn't fail the call. The listing is read
        again on every call: nothing is remembered.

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
            UnreadableFieldError: The account returned holds a value its model can't read
                or, without ``account_number``, a listed entry isn't a JSON object or its
                ``is_default`` is neither ``true``, ``false``, null, ``""`` nor absent.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(choose_account(self._state, account_number))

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
            UnreadableFieldError: The portfolio or, without ``account_number``, the default
                account holds a value its model can't read, the default account has no number
                or one that isn't ASCII letters and digits, or a listed entry isn't a JSON
                object or its ``is_default`` is neither ``true``, ``false``, null, ``""`` nor
                absent.
            RequestFailedError: A request failed, a 404 for an unknown number included.
            LoginRequiredError: The client isn't logged in; nothing is sent.
        """
        return await self._run(portfolio_profile(self._state, account_number))
