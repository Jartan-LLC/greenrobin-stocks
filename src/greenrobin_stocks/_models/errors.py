"""The exception raised for a response field the library can't read."""

from greenrobin_stocks._core import GreenrobinStocksError


class UnreadableFieldError(GreenrobinStocksError):
    """A Robinhood response holds a value the library can't read.

    Raised before the call returns, so a model you receive has every field readable. A quote
    stream raises it while you iterate, and the stream ends; see ``stream_quotes``.

    It isn't a ``RequestFailedError``: the request succeeded and its answer is what can't be
    read, so ``except RequestFailedError`` doesn't catch it.

    The message names the model, the field's path and the kind of value expected, such as
    ``StockOrder.executions[1].price: expected a decimal number``. It never holds the value
    or the rest of the response, which may be account data, and chains no other exception,
    so a logged traceback holds none of it either.
    """
