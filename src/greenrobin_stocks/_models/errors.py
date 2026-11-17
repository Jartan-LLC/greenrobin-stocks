"""The exception raised for a response field the library can't read."""

from greenrobin_stocks._core import GreenrobinStocksError


class UnreadableFieldError(GreenrobinStocksError):
    """A Robinhood response holds a value the library can't read.

    Raised when a response is read into its model, before the call returns, for the first
    field in the model's order whose value can't be read, so a model you receive has every
    field readable. Its message names the model, the path to the field and the kind of value
    expected, such as ``StockOrder.executions[1].price: expected a decimal number``; a
    response that isn't a JSON object gives ``StockOrder: expected a JSON object``. It leaves
    out the value, which may be account data, and chains no other exception, so a logged
    traceback carries none either. The response itself stays out of it.

    Example:
        A sample model, read from a response whose ``symbol`` is a number:

        >>> from greenrobin_stocks._models.base import Model, build, text_field
        >>> class Quote(Model):
        ...     symbol: str | None = text_field()
        >>> try:
        ...     build(Quote, {"symbol": 5})
        ... except UnreadableFieldError as error:
        ...     print(error)
        Quote.symbol: expected a string
    """
