"""The exception raised for a response field the library can't read."""

from greenrobin_stocks._core import GreenrobinStocksError


class UnreadableFieldError(GreenrobinStocksError):
    """A Robinhood response holds a value the library can't read.

    Raised when a response is read into its model, before the call returns, for the first
    field in the model's order whose value can't be read, so a model you receive has every
    field readable. A quote stream also raises it while you iterate, for an update with such a
    field, and the stream ends, as ``stream_quotes`` says. Its message names the model, the
    path to the field and the kind of value expected, such as
    ``StockOrder.executions[1].price: expected a decimal number``; a response that isn't a
    JSON object gives ``StockOrder: expected a JSON object``. It leaves out the value and
    the rest of the response, which may be account data, and chains no other exception, so
    a logged traceback carries none either.
    """
