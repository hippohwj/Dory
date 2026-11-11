import json
import os
import threading
import time




def exception_chain(exc: BaseException):
    """Inspect exceptions wrapped by DBOS or a database adapter."""
    stack = [exc]
    seen = set()

    while stack:
        current = stack.pop()

        if id(current) in seen:
            continue

        seen.add(id(current))
        yield current

        for attr in ("__cause__", "__context__", "orig"):
            nested = getattr(current, attr, None)

            if isinstance(nested, BaseException):
                stack.append(nested)

def classify_error(exc: BaseException) -> dict:
    chain = list(exception_chain(exc))

    sqlstate = None
    pg_diagnostics = {}
    failed_operation = None
    failed_p = None
    for e in chain:
            if hasattr(e, "failed_operation"):
                failed_operation = e.failed_operation
                failed_p = e.failed_params
                break
    for e in chain:
        

        diag = getattr(e, "diag", None)

        code = (
            getattr(e, "sqlstate", None)
            or getattr(e, "pgcode", None)
            or getattr(diag, "sqlstate", None)
        )

        if code and sqlstate is None:
            sqlstate = str(code)

        if diag is not None:
            for field in (
                "severity",
                "message_primary",
                "message_detail",
                "message_hint",
                "context",
                "schema_name",
                "table_name",
                "constraint_name",
                "source_file",
                "source_function",
                "source_line",
            ):
                value = getattr(diag, field, None)
                if value is not None:
                    pg_diagnostics.setdefault(field, value)

    names = {type(e).__name__ for e in chain}

    if sqlstate == "40001":
        category = "serialization_failure"
    elif sqlstate == "40P01":
        category = "deadlock"
    elif sqlstate == "55P03":
        category = "lock_not_available"
    elif sqlstate == "57014":
        category = "query_canceled"
    elif sqlstate == "23505":
        category = "unique_violation"
    elif sqlstate and sqlstate.startswith("08"):
        category = "db_connection_error"
    elif sqlstate:
        category = "other_db_error"
    elif "APITimeoutError" in names:
        category = "llm_api_timeout"
    elif "APIConnectionError" in names:
        category = "llm_api_connection_error"
    elif "RateLimitError" in names:
        category = "llm_rate_limit"
    elif "TimeoutError" in names:
        category = "workflow_timeout"
    else:
        category = "other_error"

    return {
        "category": category,
        "sqlstate": sqlstate,
        "error_type": type(exc).__name__,
        "error_message": str(exc),
        "exception_chain": [
            {
                "type": type(e).__name__,
                "message": str(e),
            }
            for e in chain
        ],
        "postgresql": pg_diagnostics,
        "failed_operation": failed_operation,
        "failed_params": failed_p,

    }