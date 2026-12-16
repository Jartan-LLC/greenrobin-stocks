"""Order machinery every order area shares, owned by none of them.

Package-private: nothing here is exported. The package imports nothing at package level, and
its argument checks (``increments``, ``ids``, ``choices``) and the open-order window
(``window``) import only the standard library, so any slot can import them without an import
cycle.
"""
