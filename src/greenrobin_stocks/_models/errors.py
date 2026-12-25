"""The exception raised for a response field the library can't read."""

from greenrobin_stocks._core import REPORT_ANSWER, GreenrobinStocksError


class UnreadableFieldError(GreenrobinStocksError):
    """A Robinhood response holds a value the library can't read.

    Raised before the call returns, so a model you receive has every field readable. A quote
    stream raises it while you iterate, and the stream ends; see ``stream_quotes``.

    It isn't a ``RequestFailedError``: the request succeeded and its answer is what can't be
    read, so ``except RequestFailedError`` doesn't catch it.

    The message names the model, the field's path and the kind of value expected, such as
    ``StockOrder.executions[1].price: expected a decimal number``, then says Robinhood may have
    changed its API and where to report it; the two attributes hold its two names. It never
    holds the value or the rest of the response, which may be account data, and chains no other
    exception, so a logged traceback holds none of it either.

    Attributes:
        model: The name the message leads with: the model being read, the outermost one for a
            nested field, such as ``"StockOrder"``; for an answer read without a model, the
            name the call gives it, such as ``"stream token answer"``.
        path: The field's attribute path from ``model``, such as ``"executions[1].price"``,
            or ``None`` when the record itself isn't a JSON object.
    """

    def __init__(self, *, model: str, path: str | None, expected: str) -> None:
        """Build the exception for the field at ``path`` of ``model``, naming both in the message.

        Args:
            model: The name the message leads with.
            path: The field's attribute path from ``model``, or ``None`` for the record itself.
            expected: The kind of value expected, completing ``expected <expected>``.
        """
        self.model = model
        self.path = path
        where = model if path is None else f"{model}.{path}"
        super().__init__(f"{where}: expected {expected}; {REPORT_ANSWER}")
