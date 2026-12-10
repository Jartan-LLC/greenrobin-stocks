"""A docstring that says which fields are modelled names exactly the fields the model declares.

Some model classes, and some client methods that return them, state their modelled fields in
the docstring ("Only ``orderId`` is modelled", "No field is modelled") rather than leaving the
reader to the model's ``Attributes:`` list. These tests read each such sentence and compare its
names with the declared fields of the model it speaks of: the class itself, or the model the
method returns. A field later declared or moved to ``.raw`` fails them until the sentence
follows.
"""

import inspect
import re
import types
import typing

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._models.base import Model, declared_fields

pytestmark = pytest.mark.unit

# "Only ``a``, ``b`` and ``c`` are modelled", at a sentence's or a clause's start.
ONLY = re.compile(r"\b[Oo]nly ((?:``\w+``(?:, | and )?)+) (?:is|are) modelled")
# "No field is modelled", or "No position field is modelled" for a model of positions.
NONE = re.compile(r"\bNo (?:\w+ )?field is modelled")


def stated(doc: str) -> set[str] | None:
    """The fields ``doc`` says are modelled, or ``None`` when it doesn't say."""
    text = " ".join(doc.split())
    if (only := ONLY.search(text)) is not None:
        return set(re.findall(r"``(\w+)``", only.group(1)))
    if NONE.search(text) is not None:
        return set()
    return None


def returned_model(method: object) -> type[Model]:
    """The model ``method`` returns, alone, in a list or as ``None``'s alternative."""
    returned = typing.get_type_hints(method)["return"]
    if typing.get_origin(returned) is list:
        [returned] = typing.get_args(returned)
    if isinstance(returned, types.UnionType):
        [returned] = [arg for arg in typing.get_args(returned) if arg is not type(None)]
    assert inspect.isclass(returned), returned
    assert issubclass(returned, Model), returned
    return returned


def exported_models() -> list[type[Model]]:
    exported = (getattr(greenrobin_stocks, name) for name in greenrobin_stocks.__all__)
    return [cls for cls in exported if inspect.isclass(cls) and issubclass(cls, Model)]


def stating_methods() -> list[tuple[str, object]]:
    found: list[tuple[str, object]] = []
    for cls in (Client, AsyncClient):
        for name, method in inspect.getmembers(cls, inspect.isfunction):
            if not name.startswith("_") and stated(inspect.getdoc(method) or "") is not None:
                found.append((f"{cls.__name__}.{name}", method))
    return found


MODELS = [model for model in exported_models() if stated(model.__doc__ or "") is not None]
METHODS = stating_methods()


def test_the_sentences_are_found():
    assert {model.__name__ for model in MODELS} >= {"FuturesOrder", "EventContractPosition"}
    assert {name for name, _ in METHODS} >= {
        f"{cls}.{name}"
        for cls in ("Client", "AsyncClient")
        for name in ("get_all_futures_orders", "get_card_transactions", "get_events")
    }


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model.__name__)
def test_a_models_sentence_names_its_declared_fields(model: type[Model]):
    assert stated(model.__doc__ or "") == set(declared_fields(model))


@pytest.mark.parametrize(("name", "method"), METHODS, ids=[name for name, _ in METHODS])
def test_a_methods_sentence_names_the_declared_fields_of_the_model_it_returns(
    name: str, method: object
):
    model = returned_model(method)

    assert stated(inspect.getdoc(method) or "") == set(declared_fields(model)), name
