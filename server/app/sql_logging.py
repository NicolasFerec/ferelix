"""Time individual SQL executions without logging SQL literals or bind values."""

import hashlib
import logging
import os
import re
from time import perf_counter
from typing import Any

from sqlalchemy import Engine, ExceptionContext, event

from app.models.base import Base

logger = logging.getLogger(__name__)
_TABLES = re.compile(r'\b(?:FROM|JOIN|INTO|UPDATE)\s+"?(\w+)', re.IGNORECASE)


def install_slow_query_logging(engine: Engine) -> None:
    try:
        threshold = int(os.getenv("FERELIX_SLOW_SQL_MS", "500"))
    except ValueError:
        logger.warning("Invalid FERELIX_SLOW_SQL_MS, using 500 ms")
        threshold = 500
    if threshold <= 0:
        return

    def report(context: Any, statement: str, outcome: str) -> None:
        started = getattr(context, "_ferelix_started", None)
        if started is None:
            return
        elapsed = (perf_counter() - started) * 1000
        if elapsed < threshold:
            return
        verb = statement.lstrip().partition(" ")[0].upper()
        if verb not in {"SELECT", "INSERT", "UPDATE", "DELETE", "WITH", "PRAGMA", "CREATE", "ALTER", "DROP"}:
            verb = "OTHER"
        # Only emit names from our own schema, even for raw SQL or failed statements.
        tables = sorted(Base.metadata.tables.keys() & set(_TABLES.findall(statement)))
        signature = hashlib.blake2s(statement.encode(), digest_size=6).hexdigest()
        logger.warning(
            "Slow SQL duration_ms=%.1f operation=%s query=%s tables=%s fingerprint=%s outcome=%s",
            elapsed,
            verb,
            context.execution_options.get("query_name", "unnamed"),
            ",".join(tables) or "-",
            signature,
            outcome,
        )

    @event.listens_for(engine, "before_cursor_execute")
    def start(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        context._ferelix_started = perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def finish(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        report(context, statement, "ok")

    @event.listens_for(engine, "handle_error")
    def failed(error: ExceptionContext) -> None:
        if error.execution_context is not None and error.statement:
            report(error.execution_context, error.statement, "error")
