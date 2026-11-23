"""The session setup: one full login from the checkout's ``.env``, stored for the live suite.

Run it from the checkout root, with the owner present to approve the login in the Robinhood
app, while nothing else uses the stored session::

    python -m tests.integration.setup_session

It reads ``ROBINHOOD_USERNAME`` and ``ROBINHOOD_PASSWORD`` from the ``.env`` at the checkout
root only, and is the only live-suite file that reads ``.env`` or a password. The login always
runs in full, on a client storing in a new directory beside the default session file, so it
never reuses the stored session; on success its file replaces the default one in one rename,
and on any failure the default file is left as it was. It prints ``session stored``, or the
failure in report terms, or the names of the variables ``.env`` lacks, and nothing else of its
own; the library's verification-code prompt and its warnings may also show.
Importing this module does nothing.
"""

import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Final, TextIO

from dotenv import dotenv_values

from greenrobin_stocks import Client
from tests.integration.report import failure_line

SETUP_COMMAND: Final = "python -m tests.integration.setup_session"
ENV_VARIABLES: Final = ("ROBINHOOD_USERNAME", "ROBINHOOD_PASSWORD")
STORED_LINE: Final = "session stored"
CHECKOUT_ROOT: Final = Path(__file__).resolve().parents[2]


def default_session_file() -> Path:
    """Give the session file a client built without ``session_path`` reads and stores.

    Written out: the library builds the default path only inside ``resolve_settings``, from
    all the session settings, so no library name gives the path alone. The home directory is
    read at each call, as the library reads it when a client is built.

    Returns:
        ``robinhood.session.json`` under ``.tokens`` in the home directory.
    """
    return Path.home() / ".tokens" / "robinhood.session.json"


def read_env(path: Path) -> dict[str, str | None]:
    """Read the variables of one ``.env`` file, as written, without touching the environment.

    Args:
        path: The file; no parent directory is searched, and a missing file reads empty.

    Returns:
        Each variable's value, ``None`` for a name given without one.
    """
    return dict(dotenv_values(path, interpolate=False))


def run_setup(
    env_file: Path, session_file: Path, make_client: Callable[[Path], Client], out: TextIO
) -> int:
    """Run the full login with the ``.env``'s username and password, and store its session.

    Args:
        env_file: The ``.env`` to read.
        session_file: The session file the new session replaces.
        make_client: Builds the logged-out client that stores its session in the given
            directory.
        out: Where the one result line goes.

    Returns:
        0 when the session was stored; 1 when a variable is missing, which sends nothing, or
        when the login or the replace failed, which leaves ``session_file`` as it was.
    """
    values = read_env(env_file)
    missing = [name for name in ENV_VARIABLES if not values.get(name)]
    if missing:
        _write(out, f"missing in .env: {', '.join(missing)}")
        return 1
    username, password = (values[name] or "" for name in ENV_VARIABLES)
    session_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".setup-", dir=session_file.parent))
    try:
        try:
            client = make_client(tmp)
            try:
                client.login(username, password)
            finally:
                client.close()
        except Exception as exc:
            _write(out, failure_line("login", exc))
            return 1
        try:
            (tmp / session_file.name).replace(session_file)
        except OSError as exc:
            _write(out, failure_line("setup", exc))
            return 1
        _write(out, STORED_LINE)
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _write(out: TextIO, line: str) -> None:
    out.write(line + "\n")


def main() -> int:
    """Run the setup from the checkout-root ``.env`` into the default session file.

    Returns:
        The setup's exit code.
    """
    return run_setup(
        CHECKOUT_ROOT / ".env",
        default_session_file(),
        lambda path: Client(session_path=path),
        sys.stdout,
    )


if __name__ == "__main__":
    raise SystemExit(main())
