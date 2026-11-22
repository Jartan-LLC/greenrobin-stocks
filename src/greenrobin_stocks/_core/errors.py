"""The base of the exceptions greenrobin-stocks defines."""

from typing import TypeVar, cast

_Error = TypeVar("_Error", bound="GreenrobinStocksError")


class GreenrobinStocksError(Exception):
    """The base of every exception class greenrobin-stocks defines.

    Catch it to handle any failure the library raises on purpose, without catching errors
    from your own code. Built-in exceptions the library raises, such as ``TypeError`` or
    ``ValueError`` for an argument it can't accept, do not derive from it.
    """

    def __reduce__(self) -> tuple[object, ...]:
        """Rebuild from the message and attributes, so every subclass pickles and copies.

        The default rebuilds with ``cls(*args)``, which passes the built message to a
        constructor that takes other arguments, or none.
        """
        # The built-in base's state: the instance ``__dict__``, plus ``name`` and ``path``
        # for an ``ImportError``, which keeps them outside ``__dict__``. Its state leaves out
        # ``msg``, which only its ``__init__`` sets, so that is added here.
        state = cast("tuple[object, ...]", super().__reduce__())[2:]
        if isinstance(self, ImportError):
            kept = cast("dict[str, object]", state[0]) if state else {}
            state = ({**kept, "msg": self.msg},)
        return (_rebuilt, (type(self), self.args), *state)


def _rebuilt(cls: type[_Error], args: tuple[object, ...]) -> _Error:
    # Skips ``__init__``: the message in ``args`` is already built, and the attributes
    # come back from the state ``__reduce__`` passes beside it.
    error = cls.__new__(cls)
    error.args = args
    return error
