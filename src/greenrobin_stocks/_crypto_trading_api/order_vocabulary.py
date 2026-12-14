"""The official Crypto Trading API's order paths and values.

The order job modules (``order_placement``, ``order_reads``, ``order_cancels``) and the tests
share them.
"""

# Placement stays on v1 until one of these: v2 stops reading or cancelling an order by the id
# v1's POST answers with, v2's cancel refuses an order placed through v1, Robinhood stops
# serving v1's placement, or a limit order needs the time in force only v2's schema takes.
PLACEMENT_PATH = "/api/v1/crypto/trading/orders/"
ORDERS_PATH = "/api/v2/crypto/trading/orders/"
SIDES = ("buy", "sell")
# The stop orders' times in force, as Robinhood's published v1 schema lists them (its
# ``TimeInForce`` parameter, on https://docs.robinhood.com/crypto/trading/).
TIMES_IN_FORCE = ("gtc", "gfd", "gfw", "gfm")
ORDER_TYPES = ("limit", "market", "stop_limit", "stop_loss")
ORDER_STATES = ("open", "canceled", "partially_filled", "filled", "failed")
ENDED_STATES = ("canceled", "filled", "failed")
