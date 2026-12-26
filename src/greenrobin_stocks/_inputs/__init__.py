"""The rules for the values a caller passes, owned by no slot: numbers, dates, texts, flags, paths.

Package-private: nothing here is exported. The package imports nothing at package level, and
its modules import only the standard library, so the model base and any slot can import them
without an import cycle.
"""
