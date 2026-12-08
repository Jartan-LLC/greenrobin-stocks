"""Bank reads: linked bank accounts and the transfer history.

The reads are on both clients, each guarded and one line over a routine of
``reads``, whose input checks run before anything is sent. The sub-package imports the
shared records from ``greenrobin_stocks._banking._bank_records``. The rules every banking
sub-package follows are in ``greenrobin_stocks._banking``.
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

        Nothing is filtered out: an unlinked relationship is listed with its
        ``unlinked_at`` and ``state``. Each ``BankAccount.account`` is the URL of the
        brokerage account it is linked to, equal to that account's ``Account.url``, so a
        caller matches it to ``get_all_accounts`` without another request.

        Returns:
            Every ``BankAccount``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A page's request failed or its answer can't be read: its
                kind, such as ``RequestRefusedError`` for an error status or
                ``UnexpectedResponseError`` for a malformed page, says how. No partial
                list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_linked_bank_accounts(self._state))

    @requires_login
    def get_bank_account_info(self, bank_id: str) -> BankAccount:
        """Read one linked bank account by its id.

        Args:
            bank_id: The bank account's id (``BankAccount.id``): one or more ASCII letters,
                digits and hyphens. Any other value raises and nothing is sent.

        Returns:
            The ``BankAccount``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``bank_id`` isn't a ``str``; nothing is sent.
            ValueError: ``bank_id`` isn't ASCII letters, digits and hyphens; nothing is
                sent.
            RequestFailedError: The request failed or its answer can't be read, for an id
                Robinhood doesn't know too: its kind, such as ``RequestRefusedError`` for an
                error status, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_bank_account(self._state, bank_id))

    @requires_login
    def get_bank_transfers(
        self, *, direction: Literal["received"] | None = None
    ) -> list[BankTransfer]:
        """List the bank transfers, from every page.

        With ``direction`` left ``None``, the list holds the deposits and withdrawals made
        from Robinhood; with ``"received"``, the transfers Robinhood received. Each
        ``BankTransfer`` names its bank account in ``ach_relationship``, the linked bank
        account's ``url``.

        Args:
            direction: ``None`` or ``"received"``. Any other value raises and nothing is
                sent.

        Returns:
            Every ``BankTransfer``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            ValueError: ``direction`` is neither ``None`` nor ``"received"``; nothing is
                sent.
            RequestFailedError: A page's request failed or its answer can't be read: its
                kind, such as ``RequestRefusedError`` for an error status or
                ``UnexpectedResponseError`` for a malformed page, says how. No partial
                list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_bank_transfers(self._state, direction))

    @requires_login
    def get_unified_transfers(self) -> list[UnifiedTransfer]:
        """List the transfers between accounts from the unified transfer list, from every page.

        Each ``UnifiedTransfer`` declares both sides' account ids and types, but no recorded
        reply has shown its fields: their names and types are unconfirmed, and a field the
        reply names differently reads ``None``.

        Returns:
            Every ``UnifiedTransfer``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A page's request failed or its answer can't be read: its
                kind, such as ``RequestRefusedError`` for an error status or
                ``UnexpectedResponseError`` for a malformed page, says how. No partial
                list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_unified_transfers(self._state))


class AsyncMethods(AsyncCore):
    """The bank-read methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_linked_bank_accounts(self) -> list[BankAccount]:
        """List the bank accounts linked to the login, from every page, unlinked ones included.

        Nothing is filtered out: an unlinked relationship is listed with its
        ``unlinked_at`` and ``state``. Each ``BankAccount.account`` is the URL of the
        brokerage account it is linked to, equal to that account's ``Account.url``, so a
        caller matches it to ``get_all_accounts`` without another request.

        Returns:
            Every ``BankAccount``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A page's request failed or its answer can't be read: its
                kind, such as ``RequestRefusedError`` for an error status or
                ``UnexpectedResponseError`` for a malformed page, says how. No partial
                list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_linked_bank_accounts(self._state))

    @requires_login
    async def get_bank_account_info(self, bank_id: str) -> BankAccount:
        """Read one linked bank account by its id.

        Args:
            bank_id: The bank account's id (``BankAccount.id``): one or more ASCII letters,
                digits and hyphens. Any other value raises and nothing is sent.

        Returns:
            The ``BankAccount``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``bank_id`` isn't a ``str``; nothing is sent.
            ValueError: ``bank_id`` isn't ASCII letters, digits and hyphens; nothing is
                sent.
            RequestFailedError: The request failed or its answer can't be read, for an id
                Robinhood doesn't know too: its kind, such as ``RequestRefusedError`` for an
                error status, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_bank_account(self._state, bank_id))

    @requires_login
    async def get_bank_transfers(
        self, *, direction: Literal["received"] | None = None
    ) -> list[BankTransfer]:
        """List the bank transfers, from every page.

        With ``direction`` left ``None``, the list holds the deposits and withdrawals made
        from Robinhood; with ``"received"``, the transfers Robinhood received. Each
        ``BankTransfer`` names its bank account in ``ach_relationship``, the linked bank
        account's ``url``.

        Args:
            direction: ``None`` or ``"received"``. Any other value raises and nothing is
                sent.

        Returns:
            Every ``BankTransfer``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            ValueError: ``direction`` is neither ``None`` nor ``"received"``; nothing is
                sent.
            RequestFailedError: A page's request failed or its answer can't be read: its
                kind, such as ``RequestRefusedError`` for an error status or
                ``UnexpectedResponseError`` for a malformed page, says how. No partial
                list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_bank_transfers(self._state, direction))

    @requires_login
    async def get_unified_transfers(self) -> list[UnifiedTransfer]:
        """List the transfers between accounts from the unified transfer list, from every page.

        Each ``UnifiedTransfer`` declares both sides' account ids and types, but no recorded
        reply has shown its fields: their names and types are unconfirmed, and a field the
        reply names differently reads ``None``.

        Returns:
            Every ``UnifiedTransfer``, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A page's request failed or its answer can't be read: its
                kind, such as ``RequestRefusedError`` for an error status or
                ``UnexpectedResponseError`` for a malformed page, says how. No partial
                list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_unified_transfers(self._state))
