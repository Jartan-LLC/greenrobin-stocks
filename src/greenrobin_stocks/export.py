"""Export completed stock, crypto and option orders to CSV files."""

from csv import writer
from datetime import datetime
from os import PathLike
from pathlib import Path

from greenrobin_stocks.crypto import get_all_crypto_orders, get_crypto_quote_from_id
from greenrobin_stocks.globals import login_required
from greenrobin_stocks.option_orders import get_all_option_orders
from greenrobin_stocks.orders import get_all_stock_orders
from greenrobin_stocks.request import request_get
from greenrobin_stocks.stocks import get_symbol_by_url


def fix_file_extension(file_name: str | PathLike[str]) -> Path:
    """Gives a file name the .csv suffix.

    Args:
        file_name: The name of the file.

    Returns:
        The absolute ``Path`` of ``file_name`` in the current directory, with its suffix
        added or replaced by .csv.
    """
    path = Path(file_name)
    path = path.with_suffix(".csv")
    return path.resolve()


def create_absolute_csv(
    dir_path: str | PathLike[str], file_name: str | PathLike[str] | None, order_type: str
) -> Path:
    """Creates the path of a CSV file from a directory and a file name.

    Args:
        dir_path: Absolute or relative path to the directory the file will be written to.
        file_name: The name of the file, given the .csv suffix by fix_file_extension(). If
            None, ``<order_type>_orders_<Mon-DD-YYYY>.csv`` with the current date.
        order_type: Will be 'stock', 'option', or 'crypto'.

    Returns:
        The file's absolute ``Path``.
    """
    path = Path(dir_path)
    directory = path.resolve()
    if not file_name:
        file_name = "{}_orders_{}.csv".format(
            order_type, datetime.now().astimezone().strftime("%b-%d-%Y")
        )
    else:
        file_name = fix_file_extension(file_name)
    return Path.joinpath(directory, file_name)


@login_required
def export_completed_stock_orders(
    dir_path: str | PathLike[str],
    file_name: str | PathLike[str] | None = None,
    account_number: str | None = None,
) -> None:
    """Writes all completed stock orders to a CSV file.

    A cancelled order that was partly executed is written as one row per execution.

    Args:
        dir_path: Absolute or relative path to the directory the file will be written to.
        file_name: The name of the file. If None, stock_orders_<current date>.csv.
        account_number: The Robinhood account number to get orders for. If None, the orders
            are not limited to one account.
    """
    file_path = create_absolute_csv(dir_path, file_name, "stock")
    all_orders = get_all_stock_orders(account_number=account_number)
    with file_path.open("w", newline="") as f:
        csv_writer = writer(f)
        csv_writer.writerow(
            ["symbol", "date", "order_type", "side", "fees", "quantity", "average_price"]
        )
        for order in all_orders:
            # include candled order if partial executed
            if order["state"] == "cancelled" and len(order["executions"]) > 0:
                for partial in order["executions"]:
                    csv_writer.writerow(
                        [
                            get_symbol_by_url(order["instrument"]),
                            partial["timestamp"],
                            order["type"],
                            order["side"],
                            order["fees"],
                            partial["quantity"],
                            partial["price"],
                        ]
                    )

            if order["state"] == "filled" and order["cancel"] is None:
                csv_writer.writerow(
                    [
                        get_symbol_by_url(order["instrument"]),
                        order["last_transaction_at"],
                        order["type"],
                        order["side"],
                        order["fees"],
                        order["quantity"],
                        order["average_price"],
                    ]
                )
        f.close()


@login_required
def export_completed_crypto_orders(
    dir_path: str | PathLike[str], file_name: str | PathLike[str] | None = None
) -> None:
    """Writes all completed crypto orders to a CSV file.

    Args:
        dir_path: Absolute or relative path to the directory the file will be written to.
        file_name: The name of the file. If None, crypto_orders_<current date>.csv.
    """
    file_path = create_absolute_csv(dir_path, file_name, "crypto")
    all_orders = get_all_crypto_orders()

    with file_path.open("w", newline="") as f:
        csv_writer = writer(f)
        csv_writer.writerow(
            ["symbol", "date", "order_type", "side", "fees", "quantity", "average_price"]
        )
        for order in all_orders:
            if order["state"] == "filled" and order["cancel_url"] is None:
                try:
                    fees = order["fees"]
                except KeyError:
                    fees = 0.0
                csv_writer.writerow(
                    [
                        get_crypto_quote_from_id(order["currency_pair_id"], "symbol"),
                        order["last_transaction_at"],
                        order["type"],
                        order["side"],
                        fees,
                        order["quantity"],
                        order["average_price"],
                    ]
                )
        f.close()


@login_required
def export_completed_option_orders(
    dir_path: str | PathLike[str], file_name: str | PathLike[str] | None = None
) -> None:
    """Writes all completed option orders to a CSV file, one row per leg.

    Args:
        dir_path: Absolute or relative path to the directory the file will be written to.
        file_name: The name of the file. If None, option_orders_<current date>.csv.
    """
    file_path = create_absolute_csv(dir_path, file_name, "option")
    all_orders = get_all_option_orders()
    with file_path.open("w", newline="") as f:
        csv_writer = writer(f)
        csv_writer.writerow(
            [
                "chain_symbol",
                "expiration_date",
                "strike_price",
                "option_type",
                "side",
                "order_created_at",
                "direction",
                "order_quantity",
                "order_type",
                "opening_strategy",
                "closing_strategy",
                "price",
                "processed_quantity",
            ]
        )
        for order in all_orders:
            if order["state"] == "filled":
                for leg in order["legs"]:
                    instrument_data = request_get(leg["option"])
                    if instrument_data is None:
                        # The TypeError that indexing None raised; #6 changes how a failed
                        # request reports.
                        raise TypeError("the option instrument request returned no data")
                    csv_writer.writerow(
                        [
                            order["chain_symbol"],
                            instrument_data["expiration_date"],
                            instrument_data["strike_price"],
                            instrument_data["type"],
                            leg["side"],
                            order["created_at"],
                            order["direction"],
                            order["quantity"],
                            order["type"],
                            order["opening_strategy"],
                            order["closing_strategy"],
                            order["price"],
                            order["processed_quantity"],
                        ]
                    )
        f.close()
