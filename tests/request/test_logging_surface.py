"""Every package module logs as ``docs/logging.md`` says: its own logger, no setup, redacted values.

The audit reads one module's source and returns its findings as sorted ``(line, kind)`` pairs:
over every module under ``src/greenrobin_stocks/`` it must find nothing, and over a planted
module exactly what was planted. A module logs through its module-level
``logging.getLogger(__name__)``; the one other logger the standard names is ``httpx2``, which
``_request/recordfilter`` gives its filter. No module adds a handler, a ``NullHandler``
included, sets a level or configures logging. A logged value that names a credential, a URL,
a header, a body or a query is reported unless it goes through ``redacted_url``, the
redaction the page's Never logged section sets. The match is broad on purpose: an identifier
that contains a word such as ``data``, ``request`` or ``account`` is reported, and so is a log
call on a receiver whose name contains ``log``, because a false match costs a rename or a
``redacted_url`` call while a narrower match could let a token or URL through.
"""

import ast
import importlib
import logging
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

import greenrobin_stocks

pytestmark = pytest.mark.unit

PACKAGE_DIR = Path(greenrobin_stocks.__file__).parent

LOG_METHODS = frozenset(
    {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}
)
CONFIG_CALLS = frozenset({"basicConfig", "dictConfig", "fileConfig"})
# docs/logging.md, "httpx2 and httpcore2": the filter the library adds to the httpx2 logger.
PROVIDED_LOGGERS = frozenset({("greenrobin_stocks._request.recordfilter", "httpx2")})
REDACTION = "redacted_url"
# Words of an identifier that may hold what the Never logged section keeps out of a record.
NEVER_LOGGED_WORDS = frozenset(
    {
        "access",
        "account",
        "auth",
        "authorization",
        "body",
        "data",
        "device",
        "header",
        "headers",
        "json",
        "mfa",
        "params",
        "password",
        "payload",
        "query",
        "refresh",
        "request",
        "response",
        "secret",
        "token",
        "tokens",
        "totp",
        "url",
    }
)

ROOT_LOGGER = "root logger"
LOGGER_NAME = "logger not getLogger(__name__)"
NOT_MODULE_LOGGER = "logger not the module's own"
HANDLER = "handler"
NULL_HANDLER = "NullHandler"
LEVEL = "level"
CONFIG = "configuration"


def unredacted(identifier: str) -> str:
    return f"unredacted {identifier}"


def words(identifier: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", identifier)
    return {word.lower() for word in spaced.split("_") if word}


def leaf(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def identifiers(node: ast.AST) -> Iterator[str]:
    """Yield each identifier a logged value is read from, skipping ``redacted_url`` calls.

    An attribute chain yields each attribute and, alone, a bare name: ``request.url`` yields
    ``url``, ``response.status_code`` only ``status_code``. A string subscript yields its key.
    """
    if isinstance(node, ast.Call):
        if leaf(node.func) == REDACTION:
            return
        yield from identifiers(node.func)
        for argument in (*node.args, *(keyword.value for keyword in node.keywords)):
            yield from identifiers(argument)
    elif isinstance(node, ast.Attribute):
        yield node.attr
        if not isinstance(node.value, ast.Name):
            yield from identifiers(node.value)
    elif isinstance(node, ast.Name):
        yield node.id
    elif isinstance(node, ast.Subscript):
        yield from identifiers(node.value)
        key = node.slice
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            yield key.value
        else:
            yield from identifiers(key)
    else:
        for child in ast.iter_child_nodes(node):
            yield from identifiers(child)


def is_name_argument(call: ast.Call) -> bool:
    return (
        len(call.args) == 1
        and not call.keywords
        and isinstance(call.args[0], ast.Name)
        and call.args[0].id == "__name__"
    )


class Audit(ast.NodeVisitor):
    def __init__(self, module: str) -> None:
        self.module = module
        self.logging_names: set[str] = set()
        self.imported: dict[str, str] = {}
        self.module_loggers: set[str] = set()
        self.logged = 0
        self.findings: set[tuple[int, str]] = set()

    def report(self, node: ast.expr | ast.stmt, kind: str) -> None:
        self.findings.add((node.lineno, kind))

    def logging_attribute(self, func: ast.expr) -> str | None:
        """Name the ``logging`` function ``func`` calls, or ``None`` if it isn't one."""
        if isinstance(func, ast.Name):
            return self.imported.get(func.id)
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in self.logging_names
        ):
            return func.attr
        return None

    def run(self, tree: ast.Module) -> None:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.logging_names.update(
                    (alias.asname or alias.name).split(".")[0]
                    for alias in node.names
                    if alias.name.split(".")[0] == "logging"
                )
            elif (
                isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "logging"
            ):
                self.imported.update(
                    (alias.asname or alias.name, alias.name) for alias in node.names
                )
        for statement in tree.body:
            if isinstance(statement, ast.Assign):
                value, targets = statement.value, statement.targets
            elif isinstance(statement, ast.AnnAssign):
                value, targets = statement.value, [statement.target]
            else:
                continue
            if (
                isinstance(value, ast.Call)
                and self.logging_attribute(value.func) == "getLogger"
                and is_name_argument(value)
            ):
                self.module_loggers.update(t.id for t in targets if isinstance(t, ast.Name))
        self.visit(tree)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr in {"addHandler", "handlers"}:
            self.report(node, HANDLER)
        elif node.attr == "NullHandler":
            self.report(node, NULL_HANDLER)
        elif node.attr == "setLevel":
            self.report(node, LEVEL)
        elif node.attr in CONFIG_CALLS:
            self.report(node, CONFIG)
        elif node.attr == "root" and leaf(node.value) in self.logging_names:
            self.report(node, ROOT_LOGGER)
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        name = self.imported.get(node.id)
        if name == "NullHandler":
            self.report(node, NULL_HANDLER)
        elif name in CONFIG_CALLS:
            self.report(node, CONFIG)

    def visit_Assign(self, node: ast.Assign) -> None:
        if any(isinstance(t, ast.Attribute) and t.attr == "level" for t in node.targets):
            self.report(node, LEVEL)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        called = self.logging_attribute(node.func)
        if called == "getLogger":
            self.check_logger(node)
        elif called == "Logger":
            self.report(node, LOGGER_NAME)
        elif called == "disable":
            self.report(node, LEVEL)
        elif called in LOG_METHODS:
            self.report(node, ROOT_LOGGER)
            self.check_values(node)
        elif isinstance(node.func, ast.Attribute) and node.func.attr in LOG_METHODS:
            receiver = node.func.value
            if isinstance(receiver, ast.Name) and receiver.id in self.module_loggers:
                self.logged += 1
                self.check_values(node)
            elif isinstance(receiver, ast.Call) or "log" in (leaf(receiver) or "").lower():
                self.report(node, NOT_MODULE_LOGGER)
                self.check_values(node)
        self.generic_visit(node)

    def check_logger(self, call: ast.Call) -> None:
        if is_name_argument(call):
            return
        provided = (
            len(call.args) == 1
            and isinstance(call.args[0], ast.Constant)
            and (self.module, call.args[0].value) in PROVIDED_LOGGERS
        )
        if not provided:
            self.report(call, LOGGER_NAME)

    def check_values(self, call: ast.Call) -> None:
        for argument in (*call.args, *(keyword.value for keyword in call.keywords)):
            for identifier in identifiers(argument):
                if words(identifier) & NEVER_LOGGED_WORDS:
                    self.report(call, unredacted(identifier))


def audit(source: str, module: str = "greenrobin_stocks.sample") -> Audit:
    checked = Audit(module)
    checked.run(ast.parse(source))
    return checked


def findings(source: str, module: str = "greenrobin_stocks.sample") -> list[tuple[int, str]]:
    return sorted(audit(source, module).findings)


def module_name(path: Path) -> str:
    parts = path.relative_to(PACKAGE_DIR.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


MODULES = sorted(PACKAGE_DIR.rglob("*.py"))


# Every module of the package aligns its logging to the standard


def test_the_audit_walks_every_package_module():
    assert len(MODULES) > 0
    assert PACKAGE_DIR / "_request" / "attempt.py" in MODULES


def test_no_package_module_logs_against_the_standard():
    found = [
        (module_name(path), line, kind)
        for path in MODULES
        for line, kind in findings(path.read_text(encoding="utf-8"), module_name(path))
    ]

    assert found == []


def test_the_audit_sees_the_records_the_package_logs():
    logging_modules = {
        module_name(path)
        for path in MODULES
        if audit(path.read_text(encoding="utf-8"), module_name(path)).logged
    }

    assert {
        "greenrobin_stocks._request.attempt",
        "greenrobin_stocks._sessions.login",
        "greenrobin_stocks._sessions.verification",
    } <= logging_modules


def test_each_module_logger_is_named_after_its_module_under_the_package_logger():
    loggers = {
        (name, value.name)
        for name in map(module_name, MODULES)
        for value in vars(importlib.import_module(name)).values()
        if isinstance(value, logging.Logger)
    }

    assert loggers
    assert {(module, name) for module, name in loggers if name != module} == set()
    assert all(name.startswith("greenrobin_stocks.") for _, name in loggers)


# The audit reports exactly what a planted module does against the standard


ALIGNED = """
import logging

from greenrobin_stocks._request.redaction import redacted_url

logger = logging.getLogger(__name__)
SENT = "Sent %s %s: status %d"


def sent(method, url, response, settings):
    logger.debug(SENT, method, redacted_url(url), response.status_code)
    logger.info("Saved to %s after %d s", settings.session_file, 2)
    logger.warning("Approve within %d s", settings.seconds)
"""


def test_a_module_logging_as_the_standard_says_has_no_finding():
    checked = audit(ALIGNED)

    assert sorted(checked.findings) == []
    assert checked.logged == 3


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            'import logging\nlogger = logging.getLogger("greenrobin_stocks.other")\n',
            [(2, LOGGER_NAME)],
            id="named-logger",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger()\n",
            [(2, LOGGER_NAME)],
            id="root-by-getLogger",
        ),
        pytest.param(
            "from logging import getLogger\nlogger = getLogger(__package__)\n",
            [(2, LOGGER_NAME)],
            id="imported-getLogger",
        ),
        pytest.param(
            'import logging\nlogger = logging.getLogger("httpx2")\n',
            [(2, LOGGER_NAME)],
            id="httpx2-outside-recordfilter",
        ),
        pytest.param(
            "import logging\nlogger = logging.Logger(__name__)\n",
            [(2, LOGGER_NAME)],
            id="constructed-logger",
        ),
        *(
            pytest.param(
                f'import logging\nlogging.{method}("Sent")\n',
                [(2, ROOT_LOGGER)],
                id=f"root-{method}",
            )
            for method in ("debug", "info", "warning", "error")
        ),
        pytest.param(
            'from logging import info\ninfo("Sent")\n',
            [(2, ROOT_LOGGER)],
            id="imported-root-info",
        ),
        pytest.param(
            'import logging\nlogging.root.info("Sent")\n',
            [(2, ROOT_LOGGER)],
            id="logging-root",
        ),
        pytest.param(
            'import logging\n\ndef f():\n    logging.getLogger(__name__).info("Sent")\n',
            [(4, NOT_MODULE_LOGGER)],
            id="inline-logger",
        ),
        pytest.param(
            'import logging\n\ndef f(self):\n    self.logger.info("Sent")\n',
            [(4, NOT_MODULE_LOGGER)],
            id="attribute-logger",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            "logger.addHandler(logging.StreamHandler())\n",
            [(3, HANDLER)],
            id="addHandler",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\nlogger.handlers.append(None)\n",
            [(3, HANDLER)],
            id="handlers-list",
        ),
        pytest.param(
            "import logging\nHANDLER = logging.NullHandler()\n",
            [(2, NULL_HANDLER)],
            id="NullHandler",
        ),
        pytest.param(
            "from logging import NullHandler\nHANDLER = NullHandler()\n",
            [(2, NULL_HANDLER)],
            id="imported-NullHandler",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\nlogger.setLevel(logging.DEBUG)\n",
            [(3, LEVEL)],
            id="setLevel",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\nlogger.level = 10\n",
            [(3, LEVEL)],
            id="level-assigned",
        ),
        pytest.param(
            "import logging\nlogging.disable(logging.INFO)\n",
            [(2, LEVEL)],
            id="disable",
        ),
        pytest.param(
            "import logging\nlogging.basicConfig(level=logging.DEBUG)\n",
            [(2, CONFIG)],
            id="basicConfig",
        ),
        pytest.param(
            "import logging.config\nlogging.config.dictConfig({})\n",
            [(2, CONFIG)],
            id="dictConfig",
        ),
        pytest.param(
            "from logging.config import dictConfig\ndictConfig({})\n",
            [(2, CONFIG)],
            id="imported-dictConfig",
        ),
        pytest.param(
            'import logging\nlogger = logging.getLogger(__name__)\nlogger.debug("Sent %s", url)\n',
            [(3, unredacted("url"))],
            id="url",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            'logger.debug("Sent %s", request.url.path)\n',
            [(3, unredacted("url"))],
            id="url-attribute",
        ),
        pytest.param(
            'import logging\nlogger = logging.getLogger(__name__)\nlogger.debug(f"Sent {url}")\n',
            [(3, unredacted("url"))],
            id="url-in-f-string",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            'logger.info("Logged in with %s", self.access_token)\n',
            [(3, unredacted("access_token"))],
            id="token",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            'logger.info("Stored %s", record["refreshToken"])\n',
            [(3, unredacted("refreshToken"))],
            id="token-key",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            'logger.warning("Refused: %s", response.headers.get("x"))\n',
            [(3, unredacted("headers"))],
            id="header",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            'logger.warning("Refused: %s", response.json())\n',
            [(3, unredacted("json"))],
            id="body",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            'logger.info("Logging in %s", str(password))\n',
            [(3, unredacted("password"))],
            id="password",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            'logger.info("Account %s", account_number)\n',
            [(3, unredacted("account_number"))],
            id="account-number",
        ),
        pytest.param(
            "import logging\nlogger = logging.getLogger(__name__)\n"
            'logger.debug("Sent %s", response)\n',
            [(3, unredacted("response"))],
            id="whole-response",
        ),
    ],
)
def test_the_audit_reports_what_a_module_plants(source: str, expected: list[tuple[int, str]]):
    assert findings(source) == expected


def test_the_httpx2_logger_is_the_record_filters_alone():
    source = 'import logging\nlogging.getLogger("httpx2").addFilter(None)\n'

    assert findings(source, "greenrobin_stocks._request.recordfilter") == []
    assert findings(source) == [(2, LOGGER_NAME)]
