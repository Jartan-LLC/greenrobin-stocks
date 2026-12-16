# API reference

Every name `greenrobin_stocks` exports, the names in its `__all__`. Import each from
`greenrobin_stocks`; the package's modules are private.

- `Client` and `AsyncClient`, with their public methods. `AsyncClient` has the same methods as
  coroutines; where a `Client` method returns a stream, the `AsyncClient` one gives its
  asynchronous counterpart
  ([R-7](api-convention.md#r-7-a-result-that-arrives-over-time-is-a-stream-the-caller-may-close-closing-its-client-ends-it)).
- The models those methods return, and the quote streams `stream_quotes` returns.
- The exception classes, which all derive from `GreenrobinStocksError`.

```{eval-rst}
.. automodule:: greenrobin_stocks
   :members:
   :inherited-members: BaseException, Exception, ImportError, dict, object
```

## Numbers a method accepts

A method that sends a number you pass, such as a price, a quantity, an amount, a strike or a
trail, takes it as one of:

- a `decimal.Decimal`;
- a `str` that reads as a finite decimal number, as `Decimal` reads it: surrounding whitespace, a
  sign, an exponent and digit underscores included;
- an `int`, or another integral type other than `bool`.

It refuses any other value:

- A `bool`, a `float` or a value of any other type raises `TypeError`, whose message names the
  argument and the types accepted. For a `float`, the message also says to pass the number as a
  `str`, or as a `Decimal` built from one.
- A string that doesn't read as a finite number, or a `Decimal` that isn't finite, raises
  `ValueError` naming the argument.
- A number that, written out in full, has more than 100 digits before or after the decimal point
  raises `ValueError` naming the argument.

These checks run before any request, so a refused number sends nothing. A number that passes is
sent exactly as you gave it: written out in full, with its digits, sign and trailing zeros, and
never rounded, whatever your decimal context. The method's own checks come after these: a price
off the increment Robinhood accepts, for one, is refused, not rounded
([R-6](api-convention.md#r-6-a-failure-raises)).
