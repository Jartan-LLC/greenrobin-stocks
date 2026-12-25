"""The transfer and unlink methods' surface on both clients.

The misspelt withdrawal name is gone, the three methods take the arguments 3.4.16 took
minus ``info``, declare their returns, follow the convention, match across the clients, and
state their money and unlink warnings and what each refusal has sent. Every copy of the bank
transfers' dated rule, in the docstrings, the changelog and the migration guide, gives the same
date.
"""

import inspect
import typing
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, BankAccount, BankTransfer, Client, DefaultAccountError
from greenrobin_stocks._banking._transfers.routines import refuse_other_than_default
from greenrobin_stocks._core import RemovedNameError
from tests.banking.support import flat_doc
from tests.banking.transfers.support import (
    CHECKED_FIRST,
    RELATIONSHIP_ID,
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
)
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docs_build import WITHOUT_DOCS
from tests.docstring_raises import MAY_HAVE_BEEN_PLACED_FRAGMENT, entries

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[3]

CLASSES = [Client, AsyncClient]
# Each method's positional parameters, its keyword-only ones and its return.
SIGNATURES: dict[str, tuple[list[str], list[str], object]] = {
    "deposit_funds_to_robinhood_account": (
        ["ach_relationship", "amount"],
        ["account_number", "ref_id"],
        BankTransfer,
    ),
    "withdraw_funds_to_bank_account": (
        ["ach_relationship", "amount"],
        ["account_number", "ref_id"],
        BankTransfer,
    ),
    "unlink_bank_account": (["bank_id"], [], BankAccount | None),
}
ANNOTATIONS = {
    "ach_relationship": str,
    "amount": Decimal | str | int,
    "bank_id": str,
    "account_number": str | None,
    "ref_id": str | None,
}

TRANSFER_PHRASES = [
    "moves real money",
    "never sent twice",
    "may have been made",
    "read the bank transfers before calling again",
    "a dropped connection",
    "a 5xx",
    "an unreadable reply",
    "an unreadable reply or an empty one",
    "A success reply with no body, a 204 included, can't be read, nor can one that isn't a JSON "
    "object or holds a value a field can't read; the error's ``body`` is the reply.",
    "an ``AsyncClient`` call cancelled once its request was sent",
    "the ``CancelledError`` carries no note",
]
# A deposit's or withdrawal's whole RequestFailedError entry, on one line as ``entries`` gives it:
# the warning and the lookup, with the Error handling page's section for the full rules.
TRANSFER_REQUEST_FAILED = (
    "A request failed. After some failures, such as a timeout or a 5xx, the transfer may have "
    "been made: the error then says so, and its ``ref_id`` holds the ``ref_id`` sent. Look for "
    "the transfer in ``get_bank_transfers()``, by that ``ref_id`` first, before calling again; "
    "don't rely on Robinhood deduplicating a resent ``ref_id``. The Error handling page gives "
    "the full rules: https://jartan-llc.github.io/greenrobin-stocks/error-handling.html"
    f"#{MAY_HAVE_BEEN_PLACED_FRAGMENT}"
)
# The bank transfers' dated rule: every copy names the same date, so new live evidence can't leave
# one copy behind.
CHECKED_UP_TO = "Robinhood recorded every live bank transfer checked up to 2026-12-08 against the"
# The copies in files the sdist doesn't ship.
DATED_FILES = ["CHANGELOG.md", "docs/migrating.md"]
# What a transfer says of the account it acts on, and of its reply read after the POST.
ACCOUNT_PHRASES = [
    "``None`` names the default account.",
    f"Only the default account can be named: {CHECKED_UP_TO} login's default account, whichever "
    "account it named (see the limitations page).",
    "It isn't verified whether Robinhood uses the default account or the account the bank link "
    "belongs to: with a link that belongs to another account, an IRA included, the money may "
    "move",
    "The call first reads the account listing",
    "After the request is sent, a success reply that can't be read, has no id, or names an "
    "account other than the one asked for (its ``account_id``, or the account segment of its "
    "``account`` URL as sent, ASCII letter case ignored; a null or absent value names none, and "
    "any other value that isn't ASCII counts as another) raises it too, and the transfer may have "
    "been made and its ``ref_id`` holds the one sent: see ``RequestFailedError``.",
]
# The page case before the POST stands first in its entry, before the reply case after it.
LISTING_PAGE_CASE = (
    "A page of the account listing isn't a page of results, or links off Robinhood's hosts; "
    "no money has moved. After the request is sent,"
)
UNLINK_PHRASES = [
    "even though the account was unlinked",
    "may have been unlinked",
    "every failure of it except a 4xx refusal other than a 408 or 409 carries a note saying the "
    "account may have been unlinked",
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
            "DefaultAccountError": ["; only the listing was read.", CHECKED_FIRST],
            "UnreadableFieldError": ["no money has moved"],
            "UnexpectedResponseError": ["; no money has moved."],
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


@pytest.mark.parametrize("name", TRANSFER_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_request_failed_entry_warns_the_transfer_may_have_been_made(cls: type, name: str):
    assert entries(getattr(cls, name))["RequestFailedError"] == TRANSFER_REQUEST_FAILED


@pytest.mark.parametrize("phrase", ACCOUNT_PHRASES)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_transfer_docstring_states_the_account_it_acts_on(cls: type, name: str, phrase: str):
    doc = flat_doc(getattr(cls, name))

    assert phrase in doc
    assert "names no account" not in doc
    assert "records the transfer against the account ``account_id`` names" not in doc
    assert "four live" not in doc


def test_the_default_account_error_says_a_transfers_number_is_checked_first():
    assert CHECKED_FIRST in flat_doc(DefaultAccountError)


def test_the_default_check_states_the_dated_rule():
    assert CHECKED_UP_TO in flat_doc(refuse_other_than_default)


@pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/ or CHANGELOG.md")
@pytest.mark.parametrize("path", DATED_FILES)
def test_the_changelog_and_the_guide_state_the_dated_rule(path: str):
    assert CHECKED_UP_TO in " ".join((ROOT / path).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("name", TRANSFER_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_transfer_states_the_listing_page_case_before_the_reply_case(cls: type, name: str):
    assert entries(getattr(cls, name))["UnexpectedResponseError"].startswith(LISTING_PAGE_CASE)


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
    entry = entries(getattr(cls, name))[exception]

    for phrase in REFUSAL_GUARANTEES[name][exception]:
        assert phrase in entry, phrase
