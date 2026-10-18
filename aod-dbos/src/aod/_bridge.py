"""The framework an AoD transaction runs in, as the AoD core sees it.

LifecycleController and the phases reach the framework only through
AgentBridge. aod.dbos.DbosBridge records every task call as a DBOS step,
aod.langgraph.LangGraphBridge writes it to the graph's custom stream, and
PlainBridge runs AoD with no framework at all. Another framework adds its
own implementation; nothing else in the core changes.
"""

from __future__ import annotations

import logging
import os
import socket
import time
from typing import Callable, Optional, Protocol, TypeVar

from ._types import RetryPolicy

R = TypeVar("R")

log = logging.getLogger("aod")


class AgentBridge(Protocol):
    def executor_id(self) -> str:
        """Identity of this process, recorded as the request owner (§8.2)."""
        ...

    def start_request(self, request_id: str) -> None:
        """Called once per execution of a request, after the claim and before
        the first round. DBOS skips the steps a crashed execution recorded."""
        ...

    def step(
        self, name: str, fn: Callable[[], R], retry: Optional[RetryPolicy] = None
    ) -> R:
        """Run fn, one task execution, as a unit the framework shows and
        retries. `name` reads "r<round> <PHASE> <action> <task key>"."""
        ...

    def record(self, name: str) -> None:
        """Note something AoD did without executing a task: a claim, a memo
        hit or miss, a reused compute entry, a phase change."""
        ...

    def check_before_commit(self, request_id: str) -> None:
        """Last check before V commits; raise AodError to refuse the commit.
        DBOS refuses when the body ran DBOS operations that are not AoD tasks."""
        ...


class PlainBridge:
    """AoD with no framework. Steps are direct calls, retried per the task's
    RetryPolicy, and steps and records are logged at DEBUG. Nothing reruns a
    request after a crash: the caller retries with the same request_id, and
    the claim returns the saved result once the request has committed."""

    def __init__(self, executor_id: Optional[str] = None) -> None:
        self._executor_id = executor_id or f"{socket.gethostname()}:{os.getpid()}"

    def executor_id(self) -> str:
        return self._executor_id

    def start_request(self, request_id: str) -> None:
        pass

    def step(
        self, name: str, fn: Callable[[], R], retry: Optional[RetryPolicy] = None
    ) -> R:
        log.debug("AoD %s", name)
        return call_with_retry(fn, retry)

    def record(self, name: str) -> None:
        log.debug("AoD %s", name)

    def check_before_commit(self, request_id: str) -> None:
        pass


def call_with_retry(fn: Callable[[], R], retry: Optional[RetryPolicy]) -> R:
    """Call fn, retrying exceptions the way a DBOS step with the same
    options does."""
    if retry is None or not retry.retries_allowed:
        return fn()
    delay = retry.interval_seconds
    attempts = max(retry.max_attempts, 1)
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:
            if attempt == attempts or (
                retry.should_retry is not None and not retry.should_retry(exc)
            ):
                raise
            time.sleep(delay)
            delay *= retry.backoff_rate
    raise AssertionError("unreachable")
