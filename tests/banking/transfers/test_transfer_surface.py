"""The transfer and unlink methods' surface on both clients.

The misspelt withdrawal name is gone, the three methods take the arguments 3.4.16 took
minus ``info``, declare their returns, follow the convention, match across the clients, and
state their money and unlink warnings and what each refusal has sent.
"""

import inspect
import typing
from decimal import Decimal
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, BankAccount, BankTransfer, Client
from greenrobin_stocks._banking import _transfers
from greenrobin_stocks._core import RemovedNameError
from tests.banking.support import flat_doc, raises_entries
from tests.banking.transfers.support import RELATIONSHIP_ID, RELATIONSHIP_URL, TRANSFER_NAMES
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention

pytestmark = pytest.mark.unit

CLASSES = [Client, AsyncClient]
# Each method's positional parameters, its keyword-only ones and its return.
SIGNATURES: dict[str, tuple[list[str], list[str], object]] = {
    "deposit_funds_to_robinhood_account": (
        ["ach_relationship", "amount"],
        ["account_number"],
        BankTransfer | None,
    ),
    "withdraw_funds_to_bank_account": (
        ["ach_relationship", "amount"],
        ["account_number"],
        BankTransfer | None,
    ),
    "unlink_bank_account": (["bank_id"], [], BankAccount | None),
}
ANNOTATIONS = {
    "ach_relationship": str,
    "amount": Decimal | str | int,
    "bank_id": str,
    "account_number": str | None,
}

TRANSFER_PHRASES = [
    "moves real money",
    "never sent twice",
    "may have been made",
    "read the bank transfers before calling again",
    "a read or write timeout",
    "a dropped connection",
    "a 5xx",
    "an unreadable reply",
    "a ``None`` result",
    "every failure of it except a 4xx refusal carries a note saying the transfer may have been made",
    "a 5xx, a read or write timeout and a dropped connection among them",
    "A success reply that isn't a JSON object, holds a value a field can't read or has no "
    "``id`` raises ``UnexpectedResponseError`` with the reply as ``body``; its message says "
    "the transfer may have been made.",
    "an ``AsyncClient`` call cancelled once its request was sent",
    "the ``CancelledError`` carries no note",
]
UNLINK_PHRASES = [
    "even though the account was unlinked",
    "may have been unlinked",
    "every failure of it except a 4xx refusal carries a note saying the account may have been unlinked",
    "a 5xx, a read or write timeout and a dropped connection among them",
    "an ``AsyncClient`` call cancelled once its request was sent",
    "the ``CancelledError`` carries no note",
]

INPUT_CHECKS = {
    "LoginRequiredError": ["nothing is sent"],
    "TypeError": ["nothing is sent"],
    "ValueError": ["nothing is sent"],
}
REFUSAL_GUARANTEES: dict[str, dict[str, list[str]]] = {
    **{
        name: {
            **INPUT_CHECKS,
            "ValueError": ["nothing is sent", "only the listing was read"],
            "UnreadableFieldError": ["no money has moved"],
        }
        for name in TRANSFER_NAMES
    },
    "unlink_bank_account": INPUT_CHECKS,
}


def test_the_misspelt_withdrawal_name_is_on_neither_client(client: Client):
    for owner in (Client, AsyncClient, client):
        assert not hasattr(owner, "withdrawl_funds_to_bank_account")


def test_the_misspelt_withdrawal_name_raises_the_removed_name_error_from_the_package():
    with pytest.raises(RemovedNameError, match="withdrawl_funds_to_bank_account"):
        getattr(greenrobin_stocks, "withdrawl_funds_to_bank_account")  # noqa: B009 -- the lookup is the case


# Signatures and return annotations


@pytest.mark.parametrize("name", list(SIGNATURES))
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_method_takes_its_positional_arguments_and_declares_its_return(cls: type, name: str):
    method = getattr(cls, name)
    positional, keyword_only, returns = SIGNATURES[name]

    signature = inspect.signature(method)
    assert list(signature.parameters) == ["self", *positional, *keyword_only]
    for p in positional:
        assert signature.parameters[p].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        assert signature.parameters[p].default is inspect.Parameter.empty
    for p in keyword_only:
        assert signature.parameters[p].kind is inspect.Parameter.KEYWORD_ONLY
        assert signature.parameters[p].default is None
    hints = typing.get_type_hints(method)
    assert hints == {**{p: ANNOTATIONS[p] for p in [*positional, *keyword_only]}, "return": returns}
    assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)
    assert_follows_convention(method)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        *((n, (RELATIONSHIP_URL, "100")) for n in TRANSFER_NAMES),
        ("unlink_bank_account", (RELATIONSHIP_ID,)),
    ],
    ids=[*TRANSFER_NAMES, "unlink_bank_account"],
)
def test_info_is_refused_before_anything_is_sent(
    client: Client, http: HttpMock, name: str, arguments: tuple[object, ...]
):
    method: Any = getattr(client, name)

    with pytest.raises(TypeError, match="info"):
        method(*arguments, info="state")

    assert http.calls == []


@pytest.mark.parametrize("model", [BankTransfer, BankAccount], ids=lambda m: m.__name__)
def test_the_models_are_exported_from_the_package(model: type):
    assert model.__name__ in greenrobin_stocks.__all__
    assert getattr(greenrobin_stocks, model.__name__) is model


# What the docstrings say


@pytest.mark.parametrize("phrase", TRANSFER_PHRASES)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_transfer_docstring_states_the_money_warnings(cls: type, name: str, phrase: str):
    assert phrase in flat_doc(getattr(cls, name))


@pytest.mark.parametrize("phrase", UNLINK_PHRASES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_the_unlink_docstring_states_the_unlink_warnings(cls: type, phrase: str):
    assert phrase in flat_doc(getattr(cls, "unlink_bank_account"))  # noqa: B009 -- cls is a bare type


@pytest.mark.parametrize(
    ("name", "exception"),
    [(name, exception) for name, entries in REFUSAL_GUARANTEES.items() for exception in entries],
)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_refusal_states_what_reached_robinhood(cls: type, name: str, exception: str):
    entry = raises_entries(getattr(cls, name))[exception]

    for phrase in REFUSAL_GUARANTEES[name][exception]:
        assert phrase in entry, phrase


@pytest.mark.parametrize("name", list(SIGNATURES))
def test_the_two_mixins_document_each_method_the_same_way(name: str):
    assert inspect.getdoc(getattr(_transfers.SyncMethods, name)) == inspect.getdoc(
        getattr(_transfers.AsyncMethods, name)
    )
