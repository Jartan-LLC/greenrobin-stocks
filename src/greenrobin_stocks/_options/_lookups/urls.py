"""The endpoints the option lookups send to."""

OPTION_INSTRUMENTS = "https://api.robinhood.com/options/instruments/"
OPTION_CHAINS = "https://api.robinhood.com/options/chains/"
INDEXES = "https://api.robinhood.com/indexes/"


def option_instrument_url(option_id: str) -> str:
    """The URL of one option instrument, by an id already checked."""
    return OPTION_INSTRUMENTS + option_id + "/"
