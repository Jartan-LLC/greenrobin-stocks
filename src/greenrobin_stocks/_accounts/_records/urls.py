"""The fixed URLs the account-record reads send their requests to.

Each is a constant on Robinhood's API host; a caller's value never enters one of them.
"""

API = "https://api.robinhood.com"
USER = f"{API}/user/"
BASIC_INFO = f"{API}/user/basic_info/"
INVESTMENT_PROFILE = f"{API}/user/investment_profile/"
ADDITIONAL_INFO = f"{API}/user/additional_info/"
POSITIONS = f"{API}/positions/"
DIVIDENDS = f"{API}/dividends/"
