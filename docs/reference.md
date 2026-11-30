# API reference

Every name `greenrobin_stocks` exports, the names in its `__all__`. Import each from
`greenrobin_stocks`; the package's modules are private.

- `Client` and `AsyncClient`, with their public methods. `AsyncClient` has the same methods as
  coroutines; where a `Client` method returns a stream, the `AsyncClient` one gives its
  asynchronous counterpart
  ([R-7](api-convention.md#r-7-a-result-that-arrives-over-time-is-a-stream-the-caller-closes)).
- The models those methods return, and the quote streams `stream_quotes` returns.
- The exception classes, which all derive from `GreenrobinStocksError`.

```{eval-rst}
.. automodule:: greenrobin_stocks
   :members:
   :inherited-members: BaseException, Exception, dict, object
```
