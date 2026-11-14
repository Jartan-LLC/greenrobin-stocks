"""Contains all the url endpoints for interacting with Robinhood API."""

from greenrobin_stocks.helper import id_for_chain, id_for_stock

# Login


def login_url() -> str:
    """Returns the URL of the OAuth token endpoint, for logging in."""
    return "https://api.robinhood.com/oauth2/token/"


def challenge_url(challenge_id: str) -> str:
    """Returns the URL to answer a verification challenge.

    Args:
        challenge_id: The challenge's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/challenge/{challenge_id}/respond/"


# Profiles


def account_profile_url(account_number: str | None = None) -> str:
    """Returns the URL of an account's profile.

    Args:
        account_number: The Robinhood account number. If None, the URL that lists all the
            user's accounts.

    Returns:
        The URL.
    """
    if account_number:
        return "https://api.robinhood.com/accounts/" + account_number
    return "https://api.robinhood.com/accounts/?default_to_all_accounts=true"


def basic_profile_url() -> str:
    """Returns the URL of the user's basic profile."""
    return "https://api.robinhood.com/user/basic_info/"


def investment_profile_url() -> str:
    """Returns the URL of the user's investment profile."""
    return "https://api.robinhood.com/user/investment_profile/"


def portfolio_profile_url(account_number: str | None = None) -> str:
    """Returns the URL of a portfolio's profile.

    Args:
        account_number: The Robinhood account number. If None, the URL that lists all the
            portfolios.

    Returns:
        The URL.
    """
    if account_number:
        return "https://api.robinhood.com/portfolios/" + account_number
    return "https://api.robinhood.com/portfolios/"


def security_profile_url() -> str:
    """Returns the URL of the user's security profile."""
    return "https://api.robinhood.com/user/additional_info/"


def user_profile_url() -> str:
    """Returns the URL of the user's profile."""
    return "https://api.robinhood.com/user/"


def portfolis_historicals_url(account_number: str) -> str:
    """Returns the URL of a portfolio's historical values.

    Args:
        account_number: The Robinhood account number.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/portfolios/historicals/{account_number}/"


# Stocks


def earnings_url() -> str:
    """Returns the URL of the stock earnings."""
    return "https://api.robinhood.com/marketdata/earnings/"


def events_url() -> str:
    """Returns the URL of the option events."""
    return "https://api.robinhood.com/options/events/"


def fundamentals_url() -> str:
    """Returns the URL of the stock fundamentals."""
    return "https://api.robinhood.com/fundamentals/"


def historicals_url() -> str:
    """Returns the URL of the stock historical quotes."""
    return "https://api.robinhood.com/quotes/historicals/"


def instruments_url() -> str:
    """Returns the URL of the stock instruments."""
    return "https://api.robinhood.com/instruments/"


def news_url(symbol: str) -> str:
    """Returns the URL of a stock's news.

    Args:
        symbol: The stock ticker.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/midlands/news/{symbol}/?"


def popularity_url(symbol: str) -> str:
    """Returns the URL of a stock's popularity.

    Args:
        symbol: The stock ticker, which is looked up to get its instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/instruments/{id_for_stock(symbol)}/popularity/"


def quotes_url() -> str:
    """Returns the URL of the stock quotes."""
    return "https://api.robinhood.com/quotes/"


def ratings_url(symbol: str) -> str:
    """Returns the URL of a stock's ratings.

    Args:
        symbol: The stock ticker, which is looked up to get its instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/midlands/ratings/{id_for_stock(symbol)}/"


def splits_url(symbol: str) -> str:
    """Returns the URL of a stock's splits.

    Args:
        symbol: The stock ticker, which is looked up to get its instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/instruments/{id_for_stock(symbol)}/splits/"


# account


def phoenix_url() -> str:
    """Returns the URL of the unified account information."""
    return "https://phoenix.robinhood.com/accounts/unified"


def positions_url(account_number: str | None = None) -> str:
    """Returns the URL of the stock positions.

    Args:
        account_number: The Robinhood account number to limit the positions to. If None,
            the URL is not limited to one account.

    Returns:
        The URL.
    """
    if account_number:
        return "https://api.robinhood.com/positions/?account_number=" + account_number
    return "https://api.robinhood.com/positions/"


def banktransfers_url(direction: str | None = None) -> str:
    """Returns the URL of the bank transfers.

    Args:
        direction: 'received' for the transfers initiated from the bank. Any other value
            gives the transfers initiated from Robinhood.

    Returns:
        The URL.
    """
    if direction == "received":
        return "https://api.robinhood.com/ach/received/transfers/"
    return "https://api.robinhood.com/ach/transfers/"


def cardtransactions_url() -> str:
    """Returns the URL of the debit card transactions."""
    return "https://minerva.robinhood.com/history/transactions/"


def unifiedtransfers_url() -> str:
    """Returns the URL of the unified transfers."""
    return "https://bonfire.robinhood.com/paymenthub/unified_transfers/"


def daytrades_url(account: str) -> str:
    """Returns the URL of an account's recent day trades.

    Args:
        account: The Robinhood account number.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/accounts/{account}/recent_day_trades/"


def dividends_url() -> str:
    """Returns the URL of the dividends."""
    return "https://api.robinhood.com/dividends/"


def documents_url() -> str:
    """Returns the URL of the account documents."""
    return "https://api.robinhood.com/documents/"


def withdrawl_url(bank_id: str) -> str:
    """Returns the URL of a linked bank account.

    Args:
        bank_id: The bank account's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/ach/relationships/{bank_id}/"


def linked_url(bank_id: str | None = None, unlink: bool = False) -> str:
    """Returns the URL of the linked bank accounts, or of one of them.

    Args:
        bank_id: The bank account's ID. If None, the URL that lists all of them.
        unlink: If True, the URL to unlink the bank account ``bank_id``.

    Returns:
        The URL.
    """
    if unlink:
        return f"https://api.robinhood.com/ach/relationships/{bank_id}/unlink/"
    if bank_id:
        return f"https://api.robinhood.com/ach/relationships/{bank_id}/"
    return "https://api.robinhood.com/ach/relationships/"


def margin_url() -> str:
    """Returns the URL of the margin calls."""
    return "https://api.robinhood.com/margin/calls/"


def margininterest_url() -> str:
    """Returns the URL of the margin interest charges."""
    return "https://api.robinhood.com/cash_journal/margin_interest_charges/"


def notifications_url(tracker: bool = False) -> str:
    """Returns the URL of the notifications.

    Args:
        tracker: If True, the URL of the notification tracker. Otherwise the URL of the
            notification devices.

    Returns:
        The URL.
    """
    if tracker:
        return "https://api.robinhood.com/midlands/notifications/notification_tracker/"
    return "https://api.robinhood.com/notifications/devices/"


def referral_url() -> str:
    """Returns the URL of the referrals."""
    return "https://api.robinhood.com/midlands/referral/"


def stockloan_url() -> str:
    """Returns the URL of the stock loan payments."""
    return "https://api.robinhood.com/accounts/stock_loan_payments/"


def interest_url() -> str:
    """Returns the URL of the interest payments."""
    return "https://api.robinhood.com/accounts/sweeps/"


def subscription_url() -> str:
    """Returns the URL of the subscription fees."""
    return "https://api.robinhood.com/subscription/subscription_fees/"


def wiretransfers_url() -> str:
    """Returns the URL of the wire transfers."""
    return "https://api.robinhood.com/wire/transfers"


def watchlists_url(name: str | None = None) -> str:
    """Returns the URL of the watchlists, or of a watchlist's items.

    Args:
        name: If given, the URL of the watchlist items. Otherwise the URL of the default
            watchlists.

    Returns:
        The URL.
    """
    if name:
        return "https://api.robinhood.com/midlands/lists/items/"
    return "https://api.robinhood.com/midlands/lists/default/"


# markets


def currency_url() -> str:
    """Returns the URL of the crypto currency pairs."""
    return "https://nummus.robinhood.com/currency_pairs/"


def markets_url() -> str:
    """Returns the URL of the markets."""
    return "https://api.robinhood.com/markets/"


def market_hours_url(market: str, date: str) -> str:
    """Returns the URL of a market's hours on a date.

    Args:
        market: The market's identifier code.
        date: The date, as YYYY-MM-DD.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/markets/{market}/hours/{date}/"


def movers_sp500_url() -> str:
    """Returns the URL of the S&P 500 movers."""
    return "https://api.robinhood.com/midlands/movers/sp500/"


def get_100_most_popular_url() -> str:
    """Returns the URL of the 100 most popular stocks."""
    return "https://api.robinhood.com/midlands/tags/tag/100-most-popular/"


def movers_top_url() -> str:
    """Returns the URL of the top movers."""
    return "https://api.robinhood.com/midlands/tags/tag/top-movers/"


def market_category_url(category: str) -> str:
    """Returns the URL of a market category's stocks.

    Args:
        category: The category's tag.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/midlands/tags/tag/{category}/"


# options


def aggregate_url(account_number: str | None) -> str:
    """Returns the URL of the aggregate option positions.

    Args:
        account_number: The Robinhood account number to limit the positions to. If None,
            the URL is not limited to one account.

    Returns:
        The URL.
    """
    if account_number:
        return (
            "https://api.robinhood.com/options/aggregate_positions/?account_numbers="
            + account_number
        )
    return "https://api.robinhood.com/options/aggregate_positions/"


def chains_url(symbol: str) -> str:
    """Returns the URL of a stock's option chain.

    Args:
        symbol: The stock ticker, which is looked up to get its chain ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/options/chains/{id_for_chain(symbol)}/"


def option_historicals_url(option_id: str) -> str:
    """Returns the URL of an option's historical data.

    Args:
        option_id: The option's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/options/historicals/{option_id}/"


def option_instruments_url(option_id: str | None = None) -> str:
    """Returns the URL of the option instruments, or of one of them.

    Args:
        option_id: The option's ID. If None, the URL that lists all of them.

    Returns:
        The URL.
    """
    if option_id:
        return f"https://api.robinhood.com/options/instruments/{option_id}/"
    return "https://api.robinhood.com/options/instruments/"


def option_orders_url(
    order_id: str | None = None, account_number: str | None = None, start_date: str | None = None
) -> str:
    """Returns the URL of the option orders, or of one of them.

    Args:
        order_id: The order's ID. If None, the URL that lists the orders.
        account_number: The Robinhood account number to limit the orders to.
        start_date: The earliest update date of the orders to list.

    Returns:
        The URL.
    """
    url = "https://api.robinhood.com/options/orders/"
    if order_id:
        url += f"{order_id}/"
    query_build: list[str] = []
    if account_number:
        query_build.append(f"account_numbers={account_number}")
    if start_date:
        query_build.append(f"updated_at[gte]={start_date}")

    if query_build:
        for index, value in enumerate(query_build):
            if index == 0:
                url += "?" + value
            else:
                url += "&" + value

    return url


def option_positions_url(account_number: str | None) -> str:
    """Returns the URL of the option positions.

    Args:
        account_number: The Robinhood account number to limit the positions to. If None,
            the URL is not limited to one account.

    Returns:
        The URL.
    """
    if account_number:
        return "https://api.robinhood.com/options/positions/?account_numbers=" + account_number
    return "https://api.robinhood.com/options/positions/"


def marketdata_options_url() -> str:
    """Returns the URL of the option market data."""
    return "https://api.robinhood.com/marketdata/options/"


# pricebook


def marketdata_quotes_url(stock_id: str) -> str:
    """Returns the URL of a stock's market data quote.

    Args:
        stock_id: The stock's instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/quotes/{stock_id}/"


def marketdata_pricebook_url(stock_id: str) -> str:
    """Returns the URL of a stock's pricebook snapshot.

    Args:
        stock_id: The stock's instrument ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/pricebook/snapshots/{stock_id}/"


# crypto


def order_crypto_url() -> str:
    """Returns the URL to place crypto orders."""
    return "https://nummus.robinhood.com/orders/"


def crypto_account_url() -> str:
    """Returns the URL of the crypto accounts."""
    return "https://nummus.robinhood.com/accounts/"


def crypto_currency_pairs_url() -> str:
    """Returns the URL of the crypto currency pairs."""
    return "https://nummus.robinhood.com/currency_pairs/"


def crypto_quote_url(crypto_id: str) -> str:
    """Returns the URL of a crypto's quote.

    Args:
        crypto_id: The crypto currency pair's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/forex/quotes/{crypto_id}/"


def crypto_holdings_url() -> str:
    """Returns the URL of the crypto holdings."""
    return "https://nummus.robinhood.com/holdings/"


def crypto_historical_url(crypto_id: str) -> str:
    """Returns the URL of a crypto's historical data.

    Args:
        crypto_id: The crypto currency pair's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/marketdata/forex/historicals/{crypto_id}/"


def crypto_orders_url(order_id: str | None = None) -> str:
    """Returns the URL of the crypto orders, or of one of them.

    Args:
        order_id: The order's ID. If None, the URL that lists the orders.

    Returns:
        The URL.
    """
    if order_id:
        return f"https://nummus.robinhood.com/orders/{order_id}/"
    return "https://nummus.robinhood.com/orders/"


def crypto_cancel_url(order_id: str) -> str:
    """Returns the URL to cancel a crypto order.

    Args:
        order_id: The order's ID.

    Returns:
        The URL.
    """
    return f"https://nummus.robinhood.com/orders/{order_id}/cancel/"


# orders


def cancel_url(url: str) -> str:
    """Returns the URL to cancel a stock order.

    Args:
        url: The order's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/orders/{url}/cancel/"


def option_cancel_url(order_id: str) -> str:
    """Returns the URL to cancel an option order.

    Args:
        order_id: The order's ID.

    Returns:
        The URL.
    """
    return f"https://api.robinhood.com/options/orders/{order_id}/cancel/"


def orders_url(
    order_id: str | None = None, account_number: str | None = None, start_date: str | None = None
) -> str:
    """Returns the URL of the stock orders, or of one of them.

    Args:
        order_id: The order's ID. If None, the URL that lists the orders.
        account_number: The Robinhood account number to limit the orders to.
        start_date: The earliest update date of the orders to list.

    Returns:
        The URL.
    """
    url = "https://api.robinhood.com/orders/"
    if order_id:
        url += f"{order_id}/"

    query_build: list[str] = []
    if account_number:
        query_build.append(f"account_numbers={account_number}")
    if start_date:
        query_build.append(f"updated_at[gte]={start_date}")

    if query_build:
        for index, value in enumerate(query_build):
            if index == 0:
                url += "?" + value
            else:
                url += "&" + value

    return url
