"""
GreenRobin Stocks - A Python wrapper for the Robinhood API

Modern, secure Python library for interacting with Robinhood's trading platform.
Includes support for stocks, options, crypto, and account management.

Maintainer: James Meek (the_Jamz)
Contact: james@jamz.dev
"""

__version__ = "3.4.16"
__author__ = "James Meek"
__email__ = "james@jamz.dev"
__license__ = "MIT"

from robin_stocks import gemini, robinhood, tda

__all__ = ["gemini", "robinhood", "tda"]