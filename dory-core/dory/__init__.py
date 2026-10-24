"""Dory: speculative agent transactions on PostgreSQL.

A Dory workflow is a function whose step calls, db steps (SQL on the
business database) and compute steps (usually model calls), commit once, in
one SERIALIZABLE transaction, or not at all. A host framework runs it
through the Dory Runtime interface (_runtime.py), which takes only plain
values and Dory's own types. This package imports no host framework; each
host has an adapter of its own, outside it (DBOS: dbos/_dory_adapter.py in
dory-dbos; LangGraph: dory_langgraph in dory-langgraph).

From this module: DoryRuntime (for a host, or an application that sets up
its host itself), op and the ready-made operations (dory.min, dory.add,
dory.format, ...) that compute on step results and keep their lineage,
stable_id, migrate, register_projection, the option and settings types, the
errors a Dory workflow raises, and FakeLLMServer, an OpenAI-compatible fake
model server for examples and tests.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from ._binding import business_engine, migrate_engine
from ._config import ComputeRetry, DorySettings
from ._errors import CanonicalError, ComputeStepError, DoryError, Reason, StepError
from ._fake_llm import ChatRequest, FakeLLMServer
from ._ids import stable_id
from . import _ops
from ._ops import op
from ._runtime import DoryRuntime, projector
from ._types import DoryStepOptions, DoryWorkflowOptions


def migrate(database_url: str, engine_kwargs: Optional[dict[str, Any]] = None) -> None:
    """Create or upgrade the dory_meta tables on the business database
    (Appendix B). Run at deployment, with the engine_kwargs of the
    DorySettings."""
    engine = business_engine(database_url, engine_kwargs or {})
    try:
        migrate_engine(engine)
    finally:
        engine.dispose()


def register_projection(typ: type, rule: Callable[[Any], Any]) -> None:
    """Keep only the fields of `typ` that affect a step's result (§7.2).
    Rules run before the generic ones; later registrations win."""
    projector.register(typ, rule)


__all__ = [
    "ComputeRetry",
    "DoryError",
    "DoryRuntime",
    "DorySettings",
    "DoryStepOptions",
    "DoryWorkflowOptions",
    "CanonicalError",
    "ChatRequest",
    "ComputeStepError",
    "FakeLLMServer",
    "Reason",
    "StepError",
    "migrate",
    "op",
    "register_projection",
    "stable_id",
]

# The ready-made operations, dory.min, dory.add, ...: they are not in
# __all__, since their names are those of builtins.
for _name in _ops.OPERATIONS:
    globals()[_name] = getattr(_ops, _name)
del _name
