"""The model base: how an area declares a response model, and how a payload becomes one.

An area declares a model as a subclass of ``Model`` with one annotated class attribute per
field, whose value is the specifier of the field's kind. A field is read from the payload key
of its own name, unless the class statement's ``keys`` names another for it. ``build`` reads a
payload into the model, converting every declared field at once. Each specifier is
declared to return its value type or ``None``, so a type checker checks the annotation
against it; ``guaranteed`` wraps the specifier of a field every path handing the model to a
caller fills in, so its annotation leaves ``None`` out.

The kinds that need no other model are ``FieldKind`` values: a kind module declares its
specifiers as ``kind_field(<its FieldKind>)``. A nested model and a list of models are this
module's own kinds, built by ``build`` itself.

Outside this module, ``set_at_construction`` is the one way past a model's freeze, or
another frozen dataclass's, for code completing an object before a caller receives it.
"""

import dataclasses
import inspect
import sys
from collections.abc import Callable, Collection, Mapping
from types import MappingProxyType
from typing import Any, TypeVar, cast

from greenrobin_stocks._models.errors import UnreadableFieldError

if sys.version_info >= (3, 14):
    import annotationlib

_M = TypeVar("_M", bound="Model")
_T = TypeVar("_T")

# The metadata key of a declared field's kind.
_KIND = "greenrobin_stocks.kind"

_OBJECT = "a JSON object"
_OBJECTS = "a list of JSON objects"

# Ends the message of a check on the library's own call, which only a bug in it can fail.
_REPORT_BUG = (
    "this is a bug in greenrobin-stocks: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)

# What a kind raises for a value it can't read: Python's own errors for bad input, or a
# nested build's refusal.
_REFUSALS = (TypeError, ValueError, ArithmeticError, UnreadableFieldError)


@dataclasses.dataclass(frozen=True)
class FieldKind:
    """A kind of field whose value needs no other model.

    Attributes:
        description: What a readable value is, completing ``expected <description>`` in
            the message of the ``UnreadableFieldError`` raised for a value it can't read.
        convert: Receives a present value (one that is not missing, ``None`` or ``""``)
            and returns the field's value. It refuses a value it can't read by raising
            ``TypeError``, ``ValueError`` or ``ArithmeticError``, or the
            ``UnreadableFieldError`` of a nested ``build``; ``build`` raises
            ``UnreadableFieldError`` instead, without the value and without chaining the
            exception. Any other exception is a defect in the kind and leaves ``build`` as
            raised.
        declaration_error: What is wrong with the specifier's argument, raised as a
            ``TypeError`` when the model class is defined; ``None`` when nothing is.
    """

    description: str
    convert: Callable[[Any], object]
    declaration_error: str | None = None


@dataclasses.dataclass(frozen=True)
class _NestedKind:
    model: type["Model"]
    many: bool


# Each model class's declared fields, their payload keys and their kinds, in declaration
# order. A plain dict keeps a class created at run time alive; area models are defined at
# module level, and a WeakKeyDictionary would slow the lookup in every build.
_KINDS: dict[type["Model"], tuple[tuple[str, str, FieldKind | _NestedKind], ...]] = {}


def kind_field(kind: FieldKind) -> None:
    """Declare a field of ``kind``; a kind module's specifiers return this.

    Typed ``None`` so each specifier can declare its own value type, as in
    ``def text_field() -> str | None: return kind_field(_TEXT)``.

    Args:
        kind: The field's kind.
    """
    return dataclasses.field(default=None, metadata={_KIND: kind})


def model_field(model: type[_M]) -> _M | None:
    """Declare a nested model field: a JSON object, read as a ``model`` by the same rules.

    The nested model has its own ``.raw``, and a field inside it is named by its path from
    the model being built, such as ``StockOrder.execution.price``. Any value but an object
    can't be read (``expected a JSON object``); ``{}`` reads a model whose fields are all
    ``None``.

    Define ``model`` before the class that declares this field, and annotate the field
    ``<model> | None``. A field with the same name as ``model``'s class is annotated through
    a module-qualified name, since the field's own name would shadow the class.

    Args:
        model: The nested model's class, a subclass of ``Model``.

    Returns:
        The field's declaration, for a class attribute annotated ``<model> | None``.
    """
    return dataclasses.field(default=None, metadata={_KIND: _NestedKind(model, many=False)})


def model_list_field(model: type[_M]) -> list[_M] | None:
    """Declare a list-of-models field: a JSON list of objects, read as a new list of ``model``.

    Each element is read by ``model_field``'s rules and named by its index, such as
    ``StockOrder.executions[1].price``. A value that isn't a list can't be read
    (``expected a list of JSON objects``), nor can an element that isn't an object,
    ``null`` included (``StockOrder.executions[1]: expected a JSON object``). ``[]``
    reads ``[]``.

    Define ``model`` before the class that declares this field.

    Args:
        model: The element model's class, a subclass of ``Model``.

    Returns:
        The field's declaration, for a class attribute annotated ``list[<model>] | None``.
    """
    return dataclasses.field(default=None, metadata={_KIND: _NestedKind(model, many=True)})


def guaranteed(declaration: _T | None) -> _T:
    """Type a field without ``None``: one every path handing its model to a caller fills in.

    Wrap the field's specifier, as in ``account_number: str = guaranteed(text_field())``.
    It changes the declared type only: at run time it returns ``declaration`` itself, so
    ``build`` reads the field as before, and a payload without it still reads ``None``.
    The guarantee is each such path's own: it refuses a record without the field, keeps
    only records naming a value it sent, or sets the field itself.

    Args:
        declaration: The field's specifier, such as ``text_field()``.

    Returns:
        ``declaration``, unchanged, for a class attribute annotated without ``None``.

    Example:
        >>> from greenrobin_stocks._models.base import Model, build, guaranteed, text_field
        >>> class Lot(Model):
        ...     account_number: str = guaranteed(text_field())
        >>> build(Lot, {"account_number": "5SYN0001"}).account_number
        '5SYN0001'
        >>> build(Lot, {}).account_number is None
        True
    """
    return cast("_T", declaration)


class Model:
    """The base of the response models: declared fields read by attribute, and ``.raw``.

    Declare a model's fields as annotated class attributes, each set to its kind's
    specifier; ``build`` reads a payload into it. A field is read from the payload key of
    its own name; where Robinhood's key differs, the class statement names it, as in
    ``class Order(Model, keys={"order_id": "orderId"})``. A field missing
    from the payload, sent as ``null`` or sent as ``""`` reads ``None``. A payload key the
    model doesn't declare never fails it, and stays reachable through ``.raw``. A model may
    subclass another and inherits its fields, which come first, with their keys. Declared
    fields are read-only; a model prints without its values and equals only itself.

    Example:
        >>> from greenrobin_stocks._models.base import Model, build, text_field
        >>> class Quote(Model):
        ...     symbol: str | None = text_field()
        ...     venue: str | None = text_field()
        >>> quote = build(Quote, {"symbol": "ABCD", "venue": "", "bid": "1.20"})
        >>> quote.symbol
        'ABCD'
        >>> quote.venue is None
        True
        >>> quote.raw["bid"]
        '1.20'
    """

    _payload: Mapping[str, Any] = MappingProxyType({})

    def __init_subclass__(cls, *, keys: Mapping[str, str] | None = None, **kwargs: Any) -> None:
        """Make the subclass a frozen dataclass and check its declaration.

        Args:
            keys: The payload key of each field read from a key other than its own name,
                by field name. A field the subclass inherits keeps its base's key unless
                named here.
            **kwargs: Passed on to the next class in the method resolution order.

        Raises:
            TypeError: A field is named ``raw`` or ``_payload``, has no annotation, isn't
                set to a specifier, or has a specifier argument its kind refuses; ``keys``
                names a field the class doesn't declare, gives a key that isn't a non-empty
                ``str``, or makes two fields read one key, counting a field it doesn't name
                as reading its own name. The message starts with ``<Class>.<field>:``, or
                with ``<Class>:`` when ``keys`` isn't a mapping.
        """
        super().__init_subclass__(**kwargs)
        # A caller that doesn't run a type checker can pass anything.
        if keys is not None and not isinstance(cast("object", keys), Mapping):
            msg = f"{cls.__name__}: keys must map field names to payload keys"
            raise TypeError(msg)
        # Before the dataclass, whose own error for this doesn't name the class.
        annotated = _annotated_names(cls)
        for name, value in vars(cls).items():
            if isinstance(value, dataclasses.Field) and name not in annotated:
                msg = f"{cls.__name__}.{name}: annotate the field with its type"
                raise TypeError(msg)
        dataclasses.dataclass(cls, init=False, repr=False, eq=False, frozen=True)
        # The dataclass is applied at run time, which a type checker doesn't see.
        fields = dataclasses.fields(cast("Any", cls))
        kinds = tuple((field.name, _declared_kind(cls, field)) for field in fields)
        names = [name for name, _ in kinds]
        payload_keys = _payload_keys(cls, names, cast("Mapping[object, object]", keys or {}))
        _KINDS[cls] = tuple(
            (name, key, kind) for (name, kind), key in zip(kinds, payload_keys, strict=True)
        )

    @property
    def raw(self) -> Mapping[str, Any]:
        """The data this model was read from.

        Unless the model's description says otherwise, this is the response object as
        received, the same object and unchanged.

        A model constructed directly, rather than by ``build``, reads as one built from an
        empty payload: every field ``None``, a field typed without ``None`` included, and
        ``.raw`` an empty read-only mapping.
        """
        return self._payload


def _annotated_names(cls: type[Model]) -> Collection[str]:
    if sys.version_info >= (3, 14):
        # Only the names are needed; 3.14 evaluates annotations by default and raises on
        # the first undefined name.
        return annotationlib.get_annotations(cls, format=annotationlib.Format.STRING).keys()
    return inspect.get_annotations(cls).keys()


def _declared_kind(cls: type[Model], field: dataclasses.Field[Any]) -> FieldKind | _NestedKind:
    where = f"{cls.__name__}.{field.name}"
    if field.name in {"raw", "_payload"}:
        msg = f"{where}: a model can't declare {field.name}, which holds the payload"
        raise TypeError(msg)
    kind = field.metadata.get(_KIND)
    if isinstance(kind, _NestedKind):
        # A caller that doesn't run a type checker can pass anything.
        if not _is_model_class(kind.model):
            msg = f"{where}: {kind.model!r} is not a model class"
            raise TypeError(msg)
        return kind
    if not isinstance(kind, FieldKind):
        msg = f"{where}: set the field to its kind's specifier, such as text_field()"
        raise TypeError(msg)
    if kind.declaration_error is not None:
        msg = f"{where}: {kind.declaration_error}"
        raise TypeError(msg)
    return kind


def _payload_keys(cls: type[Model], names: list[str], keys: Mapping[object, object]) -> list[str]:
    """Each declared field's payload key, in ``names``' order, checked."""
    inherited: dict[str, str] = {}
    for base in reversed(cls.__mro__[1:]):
        inherited.update((name, key) for name, key, _ in _KINDS.get(cast("type[Model]", base), ()))
    own: dict[str, str] = {}
    for name, key in keys.items():
        if name not in names:
            msg = f"{cls.__name__}.{name}: not a field the class declares"
            raise TypeError(msg)
        if not isinstance(key, str) or not key:
            msg = f"{cls.__name__}.{name}: the payload key must be a non-empty str"
            raise TypeError(msg)
        own[cast("str", name)] = key
    payload_keys = [own.get(name, inherited.get(name, name)) for name in names]
    read: set[str] = set()
    for name, key in zip(names, payload_keys, strict=True):
        if key in read:
            msg = f"{cls.__name__}.{name}: reads the key {key!r}, which another field reads"
            raise TypeError(msg)
        read.add(key)
    return payload_keys


def _is_model_class(value: object) -> bool:
    return isinstance(value, type) and issubclass(value, Model)


def declared_fields(model: type[Model]) -> tuple[str, ...]:
    """Name the fields ``model`` declares, in declaration order, inherited fields first.

    Each name is the field's attribute name; ``declared_keys`` gives the payload key each is
    read from.

    Args:
        model: The model class.

    Returns:
        The declared field names.

    Example:
        >>> from greenrobin_stocks._models.base import Model, declared_fields, text_field
        >>> class Quote(Model):
        ...     symbol: str | None = text_field()
        ...     venue: str | None = text_field()
        >>> declared_fields(Quote)
        ('symbol', 'venue')
    """
    return tuple(name for name, _, _ in _KINDS.get(model, ()))


def declared_keys(model: type[Model]) -> tuple[str, ...]:
    """Name the payload key each field of ``model`` is read from, in ``declared_fields``' order.

    A field the class statement's ``keys`` doesn't name is read from its own name. No
    payload is needed, so with a model's ``.raw`` a caller can find the received keys the
    model doesn't declare, and the declared keys it didn't receive, without reading a value.

    Args:
        model: The model class.

    Returns:
        The declared payload keys.

    Example:
        >>> from greenrobin_stocks._models.base import Model, id_field, text_field
        >>> class Order(Model, keys={"order_id": "orderId"}):
        ...     order_id: str | None = id_field()
        ...     state: str | None = text_field()
        >>> declared_keys(Order)
        ('orderId', 'state')
    """
    return tuple(key for _, key, _ in _KINDS.get(model, ()))


def build(model: type[_M], payload: object) -> _M:
    """Read ``payload`` into a ``model``, converting every declared field now.

    The payload is kept as the model's ``.raw`` and never changed. Fields are read in
    declaration order, inherited fields first, nested models and list elements depth
    first.

    Args:
        model: The model class.
        payload: The response, as parsed from JSON.

    Returns:
        The model.

    Raises:
        UnreadableFieldError: ``payload`` isn't a ``Mapping``, or holds a value the first
            unreadable field's kind can't read.

    Example:
        A response whose ``symbol`` is a number:

        >>> from greenrobin_stocks._models.base import Model, build, text_field
        >>> class Quote(Model):
        ...     symbol: str | None = text_field()
        >>> try:
        ...     build(Quote, {"symbol": 5})
        ... except UnreadableFieldError as error:
        ...     print(error)
        Quote.symbol: expected a string; Robinhood may have changed its API: report it at https://github.com/Jartan-LLC/greenrobin-stocks/issues
    """
    return _build(model, payload, model.__name__, None)


def read_field(model: type[Model], payload: object, *names: str) -> object:
    """Read one field of ``payload`` as ``build(model, payload)`` would, and nothing else.

    The field is named by its path of declared field names, never payload keys: each name
    before the last is a ``model_field`` whose model declares the next name, and each step
    is read from that field's payload key. The payload's other fields are never read, so a
    value they hold that can't be read doesn't stop the read.

    Args:
        model: The model class.
        payload: The response, as parsed from JSON.
        *names: The field's path from ``model``, such as ``"asset_currency", "code"``.

    Returns:
        The field's value as its kind reads it (a nested model built by ``build``'s rules
        when the last name is a ``model_field``), or ``None`` when the field, or a step
        before it, is missing, ``null`` or ``""``.

    Raises:
        TypeError: ``names`` is empty, names a field its model doesn't declare, or steps
            through a field that isn't a ``model_field``; the message starts with
            ``<Class>.<path>:`` and the payload isn't read.
        UnreadableFieldError: The message ``build`` raises at that step: ``payload`` or a
            step's value isn't a ``Mapping``, or the field holds a value its kind can't
            read.

    Example:
        A pair's asset code, read while its id can't be:

        >>> from greenrobin_stocks._models.base import Model, id_field, model_field, text_field
        >>> class Currency(Model):
        ...     code: str | None = text_field()
        >>> class Pair(Model):
        ...     id: str | None = id_field()
        ...     asset: Currency | None = model_field(Currency)
        >>> item = {"id": "not-a-uuid", "asset": {"code": "DOGE"}}
        >>> read_field(Pair, item, "asset", "code")
        'DOGE'
        >>> try:
        ...     build(Pair, item)
        ... except UnreadableFieldError as error:
        ...     print(error)
        Pair.id: expected a hyphenated UUID; Robinhood may have changed its API: report it at https://github.com/Jartan-LLC/greenrobin-stocks/issues
    """
    # The path is resolved before the payload is read: a bad path is the caller's defect.
    where = model.__name__
    fields = _keyed_kinds(model)
    kind: FieldKind | _NestedKind | None = None
    keys: list[str] = []
    for name in names:
        if kind is not None:
            if not isinstance(kind, _NestedKind) or kind.many:
                msg = (
                    f"{where}: not a model_field, so the path can't go on to {name!r}; "
                    f"{_REPORT_BUG}"
                )
                raise TypeError(msg)
            fields = _keyed_kinds(kind.model)
        where = f"{where}.{name}"
        found = fields.get(name)
        if found is None:
            msg = f"{where}: not a field its model declares; {_REPORT_BUG}"
            raise TypeError(msg)
        key, kind = found
        keys.append(key)
    if kind is None:
        msg = f"{where}: name the field to read; {_REPORT_BUG}"
        raise TypeError(msg)
    # Each step repeats _build's object check and _read's absent rule; the field itself is
    # read by _read, so its kind, absent rule and message are build's.
    value = payload
    for depth, key in enumerate(keys):
        if not isinstance(value, Mapping):
            path = ".".join(names[:depth]) or None
            raise UnreadableFieldError(model=model.__name__, path=path, expected=_OBJECT)
        value = cast("Mapping[str, Any]", value).get(key)
        if value is None or (isinstance(value, str) and not value):
            return None
    return _read(kind, value, model.__name__, ".".join(names))


def _keyed_kinds(model: type[Model]) -> dict[str, tuple[str, FieldKind | _NestedKind]]:
    return {name: (key, kind) for name, key, kind in _KINDS.get(model, ())}


def set_at_construction(instance: object, /, **values: object) -> None:
    """Set values past the frozen guard of an object still being constructed, in place.

    For completing an object before it is handed to a caller: a value from outside the
    payload, or a ``.raw`` other than the payload the model was built from. Afterwards the
    object is as frozen as before. Values are set as given, never converted or checked.

    Args:
        instance: A model, or another frozen dataclass instance.
        **values: The values to set, by target. On a model a target is a declared field,
            ``raw`` (the mapping ``.raw`` returns) or a private name (one leading underscore,
            not ``_payload``); on another frozen dataclass, one of its fields.

    Raises:
        TypeError: ``instance`` is neither a model nor a frozen dataclass instance, or a
            target isn't one of the above; nothing is set.

    Example:
        A bar read from one point of a series, given the series' symbol:

        >>> from greenrobin_stocks._models.base import Model, build, text_field
        >>> class Bar(Model):
        ...     symbol: str | None = text_field()
        >>> point = {"close_price": "1.20"}
        >>> bar = build(Bar, point)
        >>> set_at_construction(bar, symbol="ABCD")
        >>> bar.symbol, bar.raw is point
        ('ABCD', True)
        >>> received = {"symbol": "abcd", "close_price": "1.20"}
        >>> set_at_construction(bar, raw=received)
        >>> bar.raw is received
        True
        >>> bar.symbol = "WXYZ"
        Traceback (most recent call last):
        ...
        dataclasses.FrozenInstanceError: cannot assign to field 'symbol'
    """
    fields = _dataclass_fields(instance)
    if not isinstance(instance, Model) and fields is None:
        msg = (
            f"{type(instance).__name__}: expected a model or a frozen dataclass instance; "
            f"{_REPORT_BUG}"
        )
        raise TypeError(msg)
    # Every target is checked before any is set, so a refused call sets nothing.
    attributes = [_attribute(instance, fields, name) for name in values]
    for attribute, value in zip(attributes, values.values(), strict=True):
        object.__setattr__(instance, attribute, value)


def _dataclass_fields(instance: object) -> frozenset[str] | None:
    """The field names of a frozen dataclass instance; ``None`` for any other object."""
    if not dataclasses.is_dataclass(instance) or isinstance(instance, type):
        return None
    # Typeshed doesn't declare the parameters the dataclass decorator stores on the class.
    params: Any = getattr(type(instance), "__dataclass_params__")  # noqa: B009
    if not params.frozen:
        return None
    return frozenset(field.name for field in dataclasses.fields(instance))


def _attribute(instance: object, fields: frozenset[str] | None, name: str) -> str:
    """The attribute ``set_at_construction`` writes for the target ``name``."""
    if isinstance(instance, Model):
        if name == "raw":
            return "_payload"
        private = name.startswith("_") and not name.startswith("__") and name != "_payload"
        if private or name in declared_fields(type(instance)):
            return name
        msg = (
            f"{type(instance).__name__}.{name}: not a declared field, raw or a private name; "
            f"{_REPORT_BUG}"
        )
        raise TypeError(msg)
    if fields is not None and name in fields:
        return name
    msg = f"{type(instance).__name__}.{name}: not a field of the dataclass; {_REPORT_BUG}"
    raise TypeError(msg)


# ``owner`` is the outermost model's name and ``path`` the attribute path from it, kept apart
# because the error carries them apart; ``path`` is ``None`` for the outermost payload.
def _build(model: type[_M], payload: object, owner: str, path: str | None) -> _M:
    if not isinstance(payload, Mapping):
        raise UnreadableFieldError(model=owner, path=path, expected=_OBJECT)
    payload = cast("Mapping[str, Any]", payload)
    instance = object.__new__(model)
    object.__setattr__(instance, "_payload", payload)
    for name, key, kind in _KINDS.get(model, ()):
        field_path = name if path is None else f"{path}.{name}"
        value = _read(kind, payload.get(key), owner, field_path)
        object.__setattr__(instance, name, value)
    return instance


def _read(kind: FieldKind | _NestedKind, value: object, owner: str, path: str) -> object:
    if value is None or (isinstance(value, str) and not value):
        return None
    if isinstance(kind, _NestedKind):
        return _read_nested(kind, value, owner, path)
    read, result = _convert(kind, value)
    if not read:
        # Raised outside the except block, so the caught error isn't its context.
        raise UnreadableFieldError(model=owner, path=path, expected=kind.description)
    return result


def _convert(kind: FieldKind, value: object) -> tuple[bool, object]:
    # Any exception outside _REFUSALS is the kind's own defect and leaves build as raised.
    # Ceiling: a defect that raises a refusal type still reads as unreadable data; a kind
    # found reported that way moves to an explicit refusal signal.
    try:
        return True, kind.convert(value)
    except _REFUSALS:
        return False, None


def _read_nested(kind: _NestedKind, value: object, owner: str, path: str) -> object:
    if not kind.many:
        return _build(kind.model, value, owner, path)
    if not isinstance(value, list):
        raise UnreadableFieldError(model=owner, path=path, expected=_OBJECTS)
    items = cast("list[object]", value)
    return [_build(kind.model, item, owner, f"{path}[{index}]") for index, item in enumerate(items)]
