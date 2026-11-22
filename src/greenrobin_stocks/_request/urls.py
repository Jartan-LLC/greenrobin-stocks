"""URL builders for more than one area to share."""


def user_profile_url() -> str:
    """Return the URL of the user's profile, whose ``id`` is the user's id.

    >>> user_profile_url()
    'https://api.robinhood.com/user/'
    """
    return "https://api.robinhood.com/user/"
