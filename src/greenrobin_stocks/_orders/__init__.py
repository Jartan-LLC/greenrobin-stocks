"""Order machinery every order area shares, owned by none of them.

The choice checks (``choices``) reach further: the account-history, bank, market-data and
option-quote reads use them too.

Package-private: nothing here is exported. The package imports nothing at package level, and
its argument checks (``increments``, ``ids``, ``choices``) and the open-order window
(``window``) import only the standard library, besides the bug clause ``increments`` takes from
``_core``, which imports no other slot. Any slot can import them without an import cycle.
"""
