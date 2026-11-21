"""The live suite's read cases, one module per library area.

Each module declares module-level ``CASES: tuple[ReadCase, ...]``, the read cases of its
area, and ``NEVER_CALL: tuple[NeverCall, ...]``, the area's public methods the suite never
calls, both from ``tests.integration.registry``. A module is named for its area:
``sessions``, ``market_data``, ``accounts``, ``banking``, ``options``, ``stock_orders``,
``option_orders``, ``crypto``, ``documents``, and ``client`` for the core's methods; later
``futures``, ``streaming``, ``crypto_trading_api`` and ``ipo``.
"""
