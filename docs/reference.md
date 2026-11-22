# API reference

This page documents what `greenrobin_stocks` exports, the names listed in its `__all__`:
the two clients, `Client` and `AsyncClient`, with their public methods, the models those
methods return, the quote streams `stream_quotes` returns, and the library's exception
classes, which all derive from `GreenrobinStocksError`. `AsyncClient` has the same methods as
`Client`, as coroutines, and where a `Client` method returns a stream, the `AsyncClient` one
gives its asynchronous counterpart
([R-7](api-convention.md#r-7-a-result-that-arrives-over-time-is-a-stream-the-caller-closes)).
Import every name from `greenrobin_stocks`; the package's modules are private.

```{eval-rst}
.. automodule:: greenrobin_stocks
   :members:
   :inherited-members: BaseException, Exception, dict, object
```
