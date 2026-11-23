"""The product steps of the final-gate tool: one module per product writer.

The final gate places one order per futures or event-contract product the account has
enabled by then: the smallest size, a buy limit far from the market, rested and cancelled at
once. A writer adds a module here, never editing this file or the tool, that
declares the module-level ``STEPS: tuple[ProductStep, ...]``, each a
:class:`tests.integration.final_gate.products.ProductStep`: the product's account read, its
quote and price tick, its smallest quantity, the most a buy limit can cost, and callables that
place one buy limit, re-read an order's state and cancel it. The tool owns the rest: it chooses
the price, takes every safeguard, shows the request on the approval screen and confirms the
cancel; a step adds no output of its own. Modules run in name order; with none, the tool's
product step reads ``skipped, no product step``.

While the library places no futures or event-contract order, this package holds no module:
the product step always skips, and enabling a product on the account changes nothing at the
gate.
"""
