"""τ²-bench's adapter to the Dory Runtime (Dory design §6): the one place
where τ²'s data structures meet Dory. τ² is not changed: install() replaces
two of its functions, Orchestrator.run and generate(), while the process
runs, and uninstall() puts them back; inside the workflow each orchestrator
gets an environment of the adapter's (DoryEnvironment).

    one simulation: Orchestrator.run         → DoryRuntime.run
        a new orchestrator on the same agent,  → the workflow function; prepare
        user and task, run from its start        and repair run it again
        tau2/<domain>/<task>/<simulation ID>  → workflow_id
        a new UUID for every run              → execution_id
    generate() of the agent and of the        → run_compute_step, named by its
        user simulator                           call_name ("agent_response",
                                                 "user_simulator_response")
    Environment.get_response: a tool call     → run_db_step, named by the tool;
                                                 τ²'s tool on SQL tables
                                                 (airline.SQLAirlineTools)
    the business data of the simulation       → a slot of the Store: a copy of
                                                 the airline database of its own
    the committed SimulationRun               → returned to τ², which evaluates
                                                 it as it would without Dory

So the whole conversation, the user simulator's turns included, is one
Dory workflow: its tool calls commit together, once, or not at all. The
orchestrator's loop, the agent's and the user simulator's state and the
messages they build are workflow code. A model reply's tool calls carry the
lineage of the agent step that made them into the tool call's db step, and
the messages a model call gets carry that of the steps they came from; the
user simulator rebuilds its messages, so its calls have no lineage of their
own (Dory then compares their input). Dory's memo compares messages by what
the model sees: role, content and tool calls (the projection rules below),
not by timestamps, costs or token counts. τ²'s agent sends the whole
conversation with every model call, so after a deviation every later agent
call sees the change and runs again; repair claims what came before it and
the user simulator's calls whose input did not change.

The simulation's cost is what its model calls cost when they were made, in
every run of the workflow function; info["dory"] says what Dory did.

Supported: τ²'s half-duplex Orchestrator on the airline domain, with the
llm_agent and the user simulator (any agent and user that call generate()).
Refused: other domains, solo mode, regional (multilingual) airline settings.
"""

from __future__ import annotations

import contextvars
import logging
import re
import sys
import threading
import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Optional

from dory import _runtime as dory
from dory._codec import Tagged
from dory._errors import DoryError, Reason
from dory._types import RetryPolicy
from tau2.data_model.message import (
    AssistantMessage,
    MultiToolMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
    UserMessage,
)
from tau2.data_model.simulation import SimulationRun
from tau2.domains.airline.environment import get_environment
from tau2.domains.airline.tools import AirlineTools
from tau2.environment.environment import Environment
from tau2.environment.tool import Tool
from tau2.orchestrator.orchestrator import Orchestrator
from tau2.utils import llm_utils

from . import airline
from ._store import Slot, Store

if sys.version_info < (3, 12):  # pragma: no cover
    raise ImportError("dory-tau2 needs Python 3.12 or later, as τ² does")

# The session of the db step running in this context.
_session: contextvars.ContextVar[Optional[Any]] = contextvars.ContextVar(
    "dory_tau2_session", default=None
)


def sql_session() -> Any:
    """The SQLAlchemy session of the running tool call, which Dory controls:
    V, or a transaction outside V that is rolled back (Dory Appendix A.3)."""
    session = _session.get()
    if session is None:
        operation = "sql_session() outside a tool call of a Dory simulation"
        if dory.in_attempt():
            dory.refuse(operation)
        raise DoryError(Reason.UNSUPPORTED, operation)
    return session


# --- installing ---------------------------------------------------------------------

_ORIGINAL_RUN = Orchestrator.run
_OWN_RUN = "run" in Orchestrator.__dict__  # or inherited from BaseOrchestrator
_ORIGINAL_GENERATE = llm_utils.generate
_installed: Optional[DoryTau2] = None
_install_lock = threading.Lock()


def install(store: Store, *, verify: bool = False) -> DoryTau2:
    """Run every τ² simulation of this process as a Dory workflow on store.
    verify: after each commit, compare the simulation's tables with τ²'s
    in-memory database after the same tool calls (isolation "simulation")."""
    global _installed
    with _install_lock:
        if _installed is not None:
            raise RuntimeError("dory_tau2 is installed already")
        _register_projections()
        adapter = DoryTau2(store, verify=verify)
        Orchestrator.run = _run  # type: ignore[method-assign]
        _patch_generate(_generate)
        _installed = adapter
        return adapter


def uninstall() -> None:
    """Put τ²'s functions back."""
    global _installed
    with _install_lock:
        if _OWN_RUN:
            Orchestrator.run = _ORIGINAL_RUN  # type: ignore[method-assign]
        elif "run" in Orchestrator.__dict__:
            del Orchestrator.run
        _patch_generate(_ORIGINAL_GENERATE)
        _installed = None


def _patch_generate(replacement: Any) -> None:
    """generate() wherever τ²'s modules have imported it by name; a module
    imported later gets it from llm_utils."""
    current = (_ORIGINAL_GENERATE, _generate)
    llm_utils.generate = replacement
    for name, module in list(sys.modules.items()):
        if name.startswith("tau2.") and getattr(module, "generate", None) in current:
            module.generate = replacement  # type: ignore[attr-defined]


def _run(self: Orchestrator) -> SimulationRun:
    adapter = _installed
    if adapter is None or dory.in_attempt():
        return _ORIGINAL_RUN(self)
    return adapter.simulate(self)


# --- compute steps: model calls -----------------------------------------------------

_ledger: contextvars.ContextVar[Optional[Ledger]] = contextvars.ContextVar(
    "dory_tau2_ledger", default=None
)


def _generate(*args: Any, **kwargs: Any) -> Any:
    """τ²'s generate(): a compute step inside a Dory simulation."""
    if not dory.in_attempt():
        return _ORIGINAL_GENERATE(*args, **kwargs)
    name = kwargs.get("call_name") or "generate"
    return dory.run_compute_step(name, {}, _model_call, args, kwargs, RetryPolicy())


def _model_call(*args: Any, **kwargs: Any) -> Any:
    """The compute step's function: one model call, made now."""
    message = _ORIGINAL_GENERATE(*args, **kwargs)
    ledger = _ledger.get()
    if ledger is not None:
        ledger.model_call(kwargs.get("call_name") or "generate", message)
    return message


_model_call.__wrapped__ = _ORIGINAL_GENERATE  # type: ignore[attr-defined]  # its contract version digests τ²'s generate


# --- db steps: tool calls -----------------------------------------------------------


class DoryEnvironment(Environment):
    """The environment of a simulation's orchestrator inside the workflow:
    each tool call is a db step that runs τ²'s tool on the slot's tables."""

    def __init__(self, template: Environment, slot: Slot, ledger: Ledger) -> None:
        tools = airline.SQLAirlineTools(slot.tables, sql_session)
        super().__init__(template.get_domain_name(), template.get_policy(), tools=tools)
        self._database_url = slot.database_url
        self._ledger = ledger

    def get_response(self, message: ToolCall) -> ToolMessage:
        if not dory.in_attempt():
            dory.refuse(f"{message.name}: a tool call outside the simulation's workflow")
        return dory.run_db_step(message.name, self._invoke, (message,), {}, self._database_url)

    def _invoke(self, session: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> ToolMessage:
        """τ²'s own get_response on the controlled session. τ² turns any
        exception of a tool into an error reply; one of the database or of
        Dory is not the tool's answer, so it is raised again for Dory."""
        tools: airline.SQLAirlineTools = self.tools  # type: ignore[assignment]
        token = _session.set(session)
        tools.failure = None
        try:
            reply = Environment.get_response(self, args[0])
        finally:
            _session.reset(token)
        self._ledger.tool_runs += 1
        if tools.failure is not None:
            raise tools.failure
        return reply


# --- one simulation: one workflow -----------------------------------------------------


@dataclass
class Ledger:
    """What one simulation's model calls and tool calls did, in all runs."""

    runs: int = 0  # runs of the workflow function: prepares and repairs
    tool_runs: int = 0  # executions of a tool call's db step, replays in V included
    calls: Counter[str] = field(default_factory=Counter)
    cost: dict[str, float] = field(default_factory=dict)
    tokens: Counter[str] = field(default_factory=Counter)

    def model_call(self, name: str, message: Any) -> None:
        self.calls[name] += 1
        cost = getattr(message, "cost", None)
        if cost is not None:
            self.cost[name] = self.cost.get(name, 0.0) + cost
        for k, v in (getattr(message, "usage", None) or {}).items():
            if isinstance(v, (int, float)) and k in ("prompt_tokens", "completion_tokens"):
                self.tokens[k] += v


class DoryTau2:
    """The installed adapter: runs each simulation on a slot of the store."""

    def __init__(self, store: Store, *, verify: bool = False) -> None:
        self.store = store
        self.verify = verify
        if verify and store.isolation != "simulation":
            raise ValueError("verify needs isolation 'simulation'")

    def simulate(self, template: Orchestrator) -> SimulationRun:
        """Run the orchestrator's simulation as one Dory workflow and return
        the committed SimulationRun."""
        _check(template)
        domain, task = template.environment.get_domain_name(), template.task
        workflow_id = f"tau2/{domain}/{task.id}/{template.simulation_id}"
        ledger = Ledger()
        with self.store.open(uuid.uuid5(uuid.NAMESPACE_URL, workflow_id).hex[:12]) as slot:
            environment = DoryEnvironment(template.environment, slot, ledger)

            def simulation(task_id: str, seed: Optional[int]) -> SimulationRun:
                ledger.runs += 1
                return _ORIGINAL_RUN(_fresh(template, environment))

            token = _ledger.set(ledger)
            try:
                with _events(workflow_id) as events:
                    run = slot.runtime.run(
                        workflow_id, uuid.uuid4().hex, "tau2.simulation", simulation,
                        (task.id, template.seed), {},
                    )
            finally:
                _ledger.reset(token)
            matches = _matches_tau2(slot, run) if self.verify else None
        run.agent_cost = ledger.cost.get("agent_response")
        run.user_cost = ledger.cost.get("user_simulator_response")
        run.info = {**(run.info or {}), "dory": _report(workflow_id, ledger, events, matches)}
        return run


def _check(template: Orchestrator) -> None:
    env = template.environment
    if type(template) is not Orchestrator:
        raise DoryError(Reason.UNSUPPORTED, f"{type(template).__name__}: only τ²'s half-duplex Orchestrator")
    if env.get_domain_name() != "airline" or not isinstance(env.tools, AirlineTools):
        raise DoryError(Reason.UNSUPPORTED, f"domain {env.get_domain_name()!r}: only airline runs on SQL tables")
    if getattr(env.tools, "regional_settings", None) is not None:
        raise DoryError(Reason.UNSUPPORTED, "regional airline settings")
    if template.solo_mode or env.user_tools is not None:
        raise DoryError(Reason.UNSUPPORTED, "solo mode and user tools")


def _fresh(template: Orchestrator, environment: Environment) -> Orchestrator:
    """A new orchestrator on the template's agent, user and task, as τ²'s
    runner built it, with the simulation's environment: one run of the
    workflow function starts the conversation from its beginning."""
    return Orchestrator(
        domain=template.domain,
        agent=template.agent,
        user=template.user,
        environment=environment,
        task=template.task,
        max_steps=template.max_steps,
        max_errors=template.max_errors,
        seed=template.seed,
        solo_mode=template.solo_mode,
        simulation_id=template.simulation_id,
        validate_communication=template.validate_communication,
        timeout=template.timeout,
        call_context=template.call_context,
    )


def _matches_tau2(slot: Slot, run: SimulationRun) -> bool:
    """Whether the simulation's tables hold what τ²'s in-memory database
    holds after the simulation's tool calls."""
    memory = get_environment()
    memory.set_state(None, None, run.messages or [])
    with slot.engine.connect() as conn:
        ours = airline.load_db(conn, slot.tables)
    return ours.model_dump() == memory.tools.db.model_dump()


# --- what Dory did -------------------------------------------------------------------

_EVENT = re.compile(r"^Dory (\S+) a(\d+) (PREPARE|VALIDATE|REPAIR) (.*)$")


class _Events(logging.Handler):
    """Counts the DEBUG events of the workflows being run in this process."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.counts: dict[str, Counter[str]] = {}
        self.lock_ = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        m = _EVENT.match(record.getMessage())
        if m is None:
            return
        workflow_id, attempt, phase, action = m.groups()
        with self.lock_:
            counts = self.counts.get(workflow_id)
            if counts is None:
                return
            counts["attempts"] = max(counts["attempts"], int(attempt))
            if phase == "VALIDATE" and action == "begin V":
                counts["validates"] += 1
            elif phase == "VALIDATE" and action.startswith("deviation "):
                counts["deviations"] += 1
            elif phase == "REPAIR" and action.startswith("run the function"):
                counts["repairs"] += 1
            elif phase == "REPAIR" and action.startswith("claim "):
                counts["claimed"] += 1
            elif phase == "REPAIR" and action.startswith("reuse "):
                counts["reused"] += 1


_handler = _Events()


@contextmanager
def _events(workflow_id: str) -> Iterator[Counter[str]]:
    log = logging.getLogger("dory")
    with _handler.lock_:
        counts: Counter[str] = Counter()
        _handler.counts[workflow_id] = counts
        if _handler not in log.handlers:
            log.addHandler(_handler)
        if log.getEffectiveLevel() > logging.DEBUG:  # someone may have raised it since
            log.setLevel(logging.DEBUG)
    try:
        yield counts
    finally:
        with _handler.lock_:
            _handler.counts.pop(workflow_id, None)


def _report(
    workflow_id: str, ledger: Ledger, events: Counter[str], matches: Optional[bool]
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "workflow_id": workflow_id,
        "attempts": events["attempts"],
        "validates": events["validates"],
        "repairs": events["repairs"],
        "deviations": events["deviations"],
        "claimed_steps": events["claimed"],
        "reused_model_calls": events["reused"],
        "function_runs": ledger.runs,
        "model_calls": dict(ledger.calls),
        "tool_runs": ledger.tool_runs,
        "tokens": dict(ledger.tokens),
    }
    if matches is not None:
        report["tables_match_tau2"] = matches
    return report


# --- projection rules ----------------------------------------------------------------
# What Dory compares and records of τ²'s objects (Dory §7.2): what the model
# sees of a message, not when it was made or what it cost. Rebuilt from
# these fields, a message is τ²'s again.


def _message(m: Any) -> Tagged:
    if isinstance(m, SystemMessage):
        value: dict[str, Any] = {"role": "system", "content": m.content}
    elif isinstance(m, (AssistantMessage, UserMessage)):
        if m.is_audio:
            raise DoryError(Reason.UNSUPPORTED, "audio messages in a Dory simulation")
        value = {"role": m.role, "content": m.content, "tool_calls": m.tool_calls}
    elif isinstance(m, ToolMessage):
        value = {
            "role": "tool", "id": m.id, "content": m.content, "requestor": m.requestor,
            "error": m.error, "execution_status": m.execution_status,
        }
    else:
        return Tagged("tau2.multi_tool_message", {"role": m.role, "tool_messages": m.tool_messages})
    return Tagged("tau2.message", value)


_MESSAGES = {"system": SystemMessage, "assistant": AssistantMessage, "user": UserMessage, "tool": ToolMessage}


_projections = False  # registered


def _register_projections() -> None:
    global _projections
    if _projections:
        return
    _projections = True
    from dory import register_projection

    for typ in (SystemMessage, AssistantMessage, UserMessage, ToolMessage, MultiToolMessage):
        register_projection(typ, _message)
    register_projection(ToolCall, lambda c: Tagged(
        "tau2.tool_call",
        {"id": c.id, "name": c.name, "arguments": c.arguments, "requestor": c.requestor}))
    register_projection(Tool, lambda t: t.openai_schema)
    register_projection(SimulationRun, lambda r: Tagged("tau2.simulation_run", r.model_dump(mode="json")))
    projector = dory.projector
    projector.register_reviver("tau2.message", lambda v: _MESSAGES[v["role"]](**v))
    projector.register_reviver("tau2.multi_tool_message", lambda v: MultiToolMessage(**v))
    projector.register_reviver("tau2.tool_call", lambda v: ToolCall(**v))
    projector.register_reviver("tau2.simulation_run", SimulationRun.model_validate)


__all__ = ["DoryEnvironment", "DoryTau2", "Ledger", "install", "sql_session", "uninstall"]
