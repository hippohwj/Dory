"""What the adapter's wrappers know of the run of the graph that calls them."""

from __future__ import annotations

import contextlib
import contextvars
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Optional

from dory import Dory, RetryPolicy
from toolspec.reduction import Reduction


@dataclass
class Run:
    """One run of the graph."""

    dory: Dory
    db_tools: Mapping[str, Reduction]  # the db tools of the graph's ToolNodes, by name
    node: str  # the node that runs: the name of its model calls
    compute_retry: Optional[RetryPolicy]
    node_retry: Optional[RetryPolicy] = None  # of the node that runs
    shown: set[str] = field(default_factory=set)  # the variables shown to the model so far

    @property
    def binds(self) -> bool:
        return any(reduction.bound for reduction in self.db_tools.values())


_run: contextvars.ContextVar[Optional[Run]] = contextvars.ContextVar("dory_langgraph_run", default=None)

# Inside a call's callback: what runs there.
_inside: contextvars.ContextVar[Any] = contextvars.ContextVar("dory_langgraph_inside", default=None)

REASON = "reason"  # a model, or a tool that is not a db tool
DATA = "data"  # a function marked @db_step


def running() -> Optional[Run]:
    """The run of the graph this is called in; None outside one, and inside a
    call's callback, where everything is what it is without Dory."""
    return _run.get() if _inside.get() is None else None


def in_a_run() -> bool:
    return _run.get() is not None


@contextlib.contextmanager
def entered(run: Run) -> Iterator[Run]:
    token = _run.set(run)
    try:
        yield run
    finally:
        _run.reset(token)


@contextlib.contextmanager
def inside(what: Any) -> Iterator[None]:
    token = _inside.set(what)
    try:
        yield
    finally:
        _inside.reset(token)


def executing() -> Any:
    """What runs in the callback this is called in, if any."""
    return _inside.get()
