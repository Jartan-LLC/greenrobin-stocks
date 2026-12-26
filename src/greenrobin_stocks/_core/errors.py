"""The core exceptions: the base of every one greenrobin-stocks defines, and the client's own."""

from typing import Final, TypeVar, cast

_Error = TypeVar("_Error", bound="GreenrobinStocksError")

_ISSUES_URL: Final = "https://github.com/Jartan-LLC/greenrobin-stocks/issues"

# Ends the message of a check that fails only through a defect in this library.
REPORT_BUG: Final = f"this is a bug in greenrobin-stocks: report it at {_ISSUES_URL}"

# Ends the message of an error about an answer of Robinhood's the library can't use.
REPORT_ANSWER: Final = f"Robinhood may have changed its API: report it at {_ISSUES_URL}"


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
        # The built-in base's state: the instance ``__dict__``, plus whatever that base keeps
        # outside it, such as an ``ImportError``'s ``name`` and ``path``.
        state = cast("tuple[object, ...]", super().__reduce__())[2:]
        return (_rebuilt, (type(self), self.args), *state)


def _rebuilt(cls: type[_Error], args: tuple[object, ...]) -> _Error:
    # Every exception pickle names this function by module and name: moving or renaming it
    # stops exceptions pickled earlier from loading.
    # Skips ``__init__``: the message in ``args`` is already built, and the attributes
    # come back from the state ``__reduce__`` passes beside it.
    error = cls.__new__(cls)
    error.args = args
    return error


class LoginRequiredError(GreenrobinStocksError):
    """A method that needs a logged-in client was called on one that isn't logged in.

    ``refresh_token()`` raises it too when a logout ends the client's login during the call.
    ``FullLoginRequiredError``, raised when the session can't be renewed, derives from it, so
    ``except LoginRequiredError`` catches every failure whose remedy is to call ``login()``.
    """


class RemovedNameError(GreenrobinStocksError, ImportError):
    """A package-level name 3.4.16 exported was used; 4.0.0 removed it.

    Most of these names are ``Client`` methods in 4.0.0; the migration guide the message
    links says what to use instead of each one.

    It derives from ``ImportError`` so that ``from greenrobin_stocks import <name>`` keeps
    its message: Python replaces an ``AttributeError`` raised there with a bare one. So
    ``hasattr(greenrobin_stocks, name)`` and ``getattr`` with a default raise it too, rather
    than answering ``False`` or the default: they catch only ``AttributeError``.
    """

    def __init__(self, name: str) -> None:
        """Build the error for ``name``, a name in ``REMOVED_NAMES``.

        Args:
            name: The removed name the caller used.
        """
        super().__init__(
            f"greenrobin_stocks.{name} was removed in 4.0.0: the migration guide,"
            " https://jartan-llc.github.io/greenrobin-stocks/migrating.html, says what"
            " to use instead, most often a method of greenrobin_stocks.Client"
            " (rh = greenrobin_stocks.Client())",
            name="greenrobin_stocks",
        )

    def __reduce__(self) -> tuple[object, ...]:
        """Rebuild as the base does, adding ``msg``, which ``ImportError``'s state leaves out."""
        rebuild, args, *state = super().__reduce__()
        kept = cast("dict[str, object]", state[0]) if state else {}
        return (rebuild, args, {**kept, "msg": self.msg})
