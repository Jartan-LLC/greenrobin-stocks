"""Check that a model's key dict covers the fields declared after its earlier ones."""

from collections.abc import Iterable

from greenrobin_stocks._models.base import Model, declared_fields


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
