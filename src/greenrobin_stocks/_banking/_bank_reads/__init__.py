"""The reads of linked bank accounts and transfer history, on both clients.

``greenrobin_stocks._banking`` states the rules every banking sub-package follows.
"""

from typing import Literal

from greenrobin_stocks._banking._bank_reads.models import UnifiedTransfer as UnifiedTransfer
from greenrobin_stocks._banking._bank_reads.reads import (
    read_bank_account,
    read_bank_transfers,
    read_linked_bank_accounts,
    read_unified_transfers,
)
from greenrobin_stocks._banking._bank_records import BankAccount, BankTransfer
from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login

__all__: list[str] = ["UnifiedTransfer"]

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The bank-read methods on ``Client``."""

    @requires_login
    def get_linked_bank_accounts(self) -> list[BankAccount]:
        """List the bank accounts linked to the login, from every page, unlinked ones included.

        An unlinked account is listed with its ``unlinked_at`` and ``state``. Each
        ``BankAccount.account`` equals the linked brokerage account's ``Account.url``, so it
        matches ``get_all_accounts`` without another request.

        Returns:
            Every bank account, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_linked_bank_accounts(self._state))

    @requires_login
    def get_bank_account_info(self, bank_id: str) -> BankAccount:
        """Read one linked bank account by its id.

        Args:
            bank_id: The bank account's id (``BankAccount.id``).

        Returns:
            The bank account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``bank_id`` isn't a ``str``.
            ValueError: ``bank_id`` isn't ASCII letters, digits and hyphens.
            RequestFailedError: A request failed.
            RequestRefusedError: Robinhood answers 404 for a ``bank_id`` it doesn't know.
            UnexpectedResponseError: The answer isn't JSON, an empty one included.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_bank_account(self._state, bank_id))

    @requires_login
    def get_bank_transfers(
        self, *, direction: Literal["received"] | None = None
    ) -> list[BankTransfer]:
        """List the bank transfers, from every page.

        Args:
            direction: ``None`` for the deposits and withdrawals made from Robinhood, or
                ``"received"`` for the transfers Robinhood received.

        Returns:
            Every transfer, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``direction`` is neither ``None`` nor a ``str``.
            ValueError: ``direction`` is a ``str`` other than ``"received"``.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_bank_transfers(self._state, direction))

    @requires_login
    def get_unified_transfers(self) -> list[UnifiedTransfer]:
        """List the transfers between accounts from the unified transfer list, from every page.

        What each record's account ids name is confirmed only on internal records, as
        ``UnifiedTransfer`` says.

        Returns:
            Every transfer, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_unified_transfers(self._state))


class AsyncMethods(AsyncCore):
    """The bank-read methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_linked_bank_accounts(self) -> list[BankAccount]:
        """List the bank accounts linked to the login, from every page, unlinked ones included.

        An unlinked account is listed with its ``unlinked_at`` and ``state``. Each
        ``BankAccount.account`` equals the linked brokerage account's ``Account.url``, so it
        matches ``get_all_accounts`` without another request.

        Returns:
            Every bank account, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_linked_bank_accounts(self._state))

    @requires_login
    async def get_bank_account_info(self, bank_id: str) -> BankAccount:
        """Read one linked bank account by its id.

        Args:
            bank_id: The bank account's id (``BankAccount.id``).

        Returns:
            The bank account.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``bank_id`` isn't a ``str``.
            ValueError: ``bank_id`` isn't ASCII letters, digits and hyphens.
            RequestFailedError: A request failed.
            RequestRefusedError: Robinhood answers 404 for a ``bank_id`` it doesn't know.
            UnexpectedResponseError: The answer isn't JSON, an empty one included.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_bank_account(self._state, bank_id))

    @requires_login
    async def get_bank_transfers(
        self, *, direction: Literal["received"] | None = None
    ) -> list[BankTransfer]:
        """List the bank transfers, from every page.

        Args:
            direction: ``None`` for the deposits and withdrawals made from Robinhood, or
                ``"received"`` for the transfers Robinhood received.

        Returns:
            Every transfer, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``direction`` is neither ``None`` nor a ``str``.
            ValueError: ``direction`` is a ``str`` other than ``"received"``.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_bank_transfers(self._state, direction))

    @requires_login
    async def get_unified_transfers(self) -> list[UnifiedTransfer]:
        """List the transfers between accounts from the unified transfer list, from every page.

        What each record's account ids name is confirmed only on internal records, as
        ``UnifiedTransfer`` says.

        Returns:
            Every transfer, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_unified_transfers(self._state))
