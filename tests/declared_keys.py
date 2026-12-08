"""Check a model's declared keys, and the keys it leaves in ``.raw``."""

import dataclasses
import re
from collections.abc import Iterable, Mapping

from greenrobin_stocks._models.base import Model, declared_fields
from greenrobin_stocks._models.model import _KIND


def declared_kinds(model: type) -> dict[str, object]:
    """Return each field ``model`` declares, with the kind its field specifier set."""
    return {f.name: f.metadata[_KIND] for f in dataclasses.fields(model)}


def assert_last_declared_fields(model: type[Model], keys: Iterable[str]) -> None:
    """Assert that ``keys``, in order, are the last fields ``model`` declares.

    A model's new fields go after its earlier ones, so a field declared later with no entry
    in the key dict fails here.

    Args:
        model: The model whose declared fields are checked.
        keys: The key dict's keys, or any names in declaration order.
    """
    names = tuple(keys)
    assert declared_fields(model)[-len(names) :] == names


def assert_in_raw_only(model: type[Model], read: Model, sent: Mapping[str, object]) -> None:
    """Assert that each key of ``sent`` is no field of ``model``, only in ``read.raw`` as sent.

    Args:
        model: The model the keys must not be declared on.
        read: A model of that class built from an answer holding the keys.
        sent: Each key with the value the answer held.
    """
    for name, value in sent.items():
        assert name not in declared_fields(model), name
        assert not hasattr(read, name), name
        assert read.raw[name] == value, name


def assert_kept_in_raw(model: type[Model], read: Model, sent: Mapping[str, object]) -> None:
    """Assert ``assert_in_raw_only``, and that the class docstring names each key of ``sent``.

    Each key must be named as ``name`` (in double backticks), and not as an ``Attributes:``
    entry.

    Args:
        model: The model the keys must not be declared on.
        read: A model of that class built from an answer holding the keys.
        sent: Each key with the value the answer held.
    """
    assert_in_raw_only(model, read, sent)
    doc = model.__doc__ or ""
    for name in sent:
        assert f"``{name}``" in doc, name
        assert re.search(rf"^\s*{re.escape(name)}:", doc, re.MULTILINE) is None, name
