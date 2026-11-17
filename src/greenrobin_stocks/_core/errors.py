"""The base of the exceptions greenrobin-stocks defines."""


class GreenrobinStocksError(Exception):
    """The base of every exception class greenrobin-stocks defines.

    Catch it to handle any failure the library raises on purpose, without catching errors
    from your own code. Built-in exceptions the library raises, such as ``TypeError`` or
    ``ValueError`` for an argument it can't accept, do not derive from it.
    """
