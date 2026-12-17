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
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(list_accounts(self._state))

    @requires_login
    def load_account_profile(self, *, account_number: str | None = None) -> Account:
        """Read the account a call acts on: the default account, or the one asked for.

        With no ``account_number``, this is the default account: the one Robinhood marks, or
        the only listed account; with one, it is that account. The account listing is read on
        every call, and a given number is matched against it.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: A listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` other than ``true``, ``false``, ``null``
                or ``""``, or, given ``account_number``, has an ``account_number`` that isn't a
                string; or the account's entry holds a value its model can't read.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(choose_account(self._state, account_number))

    @requires_login
    def load_portfolio_profile(self, *, account_number: str | None = None) -> Portfolio:
        """Read the portfolio profile of the default account, or of the one asked for.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's portfolio.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: The portfolio holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                other than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``,
                has an ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or the portfolio is of another account than the
                one read, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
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
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(list_accounts(self._state))

    @requires_login
    async def load_account_profile(self, *, account_number: str | None = None) -> Account:
        """Read the account a call acts on: the default account, or the one asked for.

        With no ``account_number``, this is the default account: the one Robinhood marks, or
        the only listed account; with one, it is that account. The account listing is read on
        every call, and a given number is matched against it.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: A listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` other than ``true``, ``false``, ``null``
                or ``""``, or, given ``account_number``, has an ``account_number`` that isn't a
                string; or the account's entry holds a value its model can't read.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(choose_account(self._state, account_number))

    @requires_login
    async def load_portfolio_profile(self, *, account_number: str | None = None) -> Portfolio:
        """Read the portfolio profile of the default account, or of the one asked for.

        Args:
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            The account's portfolio.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits only, isn't one of
                the listed accounts, or matches two of them only when letter case is ignored.
            UnreadableFieldError: The portfolio holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                other than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``,
                has an ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page of the account listing isn't a page of results,
                or links off Robinhood's hosts; or the portfolio is of another account than the
                one read, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(portfolio_profile(self._state, account_number))
