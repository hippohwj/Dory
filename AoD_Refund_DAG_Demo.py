#!/usr/bin/env python3
"""AoD refund demo: executable DAG, automatic repair, and live buffered SQL.

Python 3.10+, SQLite 3.37+; standard library only; no API key required.
RefundModel is a reproducible stand-in for three separate LLM calls.

    python3 AoD_Refund_DAG_Demo.py
    python3 AoD_Refund_DAG_Demo.py --concurrent-refund 0
    python3 AoD_Refund_DAG_Demo.py --concurrent-refund 500
    python3 AoD_Refund_DAG_Demo.py --plain
    python3 AoD_Refund_DAG_Demo.py --test

The default run prepares $400, observes another transaction's $400 refund,
reuses L0/L1, calls only L2 again, and commits $100. Dollar-valued CLI flags
are converted to integer cents. --plain exposes the stale-decision baseline.

READING ORDER
1. plain_refund_agent(): original business logic with explicit L0/SQL1/SQL2/L1/L2.
2. agent_driver(): the same task using Runtime; no manual application resumption.
3. Operation / Runtime: implementation + argument recipes for pending operations.
4. Node / Store: immutable per-attempt results, dependencies, and exact-value memo.
5. Scheduler: bind completed results and execute dependency-ready pending nodes.
6. Engine: final transaction, rollback on a miss, DAG repair, then fresh validation.

APPLICATION DEPENDENCIES
L0 -> SQL1 evidence -> L1 analysis/recommendation B
L0 -> SQL2 cumulative refunds X
(L1, SQL2) -> A = min(B, max(0, 50000-X))
(L1, A) -> L2 notification -> result -> write commands -> effect completion
The workflow root includes both the returned value and required database effects.
L1's complete request excludes X. SQL additionally has conservative order edges.

WHAT CHANGED
Runtime methods now DECLARE operations and return OpRefs to future outputs.
Operation.args stores nested literals and logical operation references; Node.args
stores the corresponding executed references. Scheduler.bindings maps operation
keys to result-node IDs. Unbound operations are pending, so downstream recipes
survive a missing LLM call without restoring application locals or a Python stack.
RepairState is captured automatically by the scheduler/Engine, not the application.

NAMING
Labels combine a descriptive name with a type and stable number: @pure0..7,
@L0..2, @query1..2, and @sql_each0. The suffix is descriptive, not an execution
order or code version. rt.pure("refund_amount@pure4", analysis, cumulative)
uses the SAME label for its registered helper and its default operation key.
Model-call slots and keys likewise share names, e.g. "analysis@L1". An optional
key distinguishes multiple uses of one helper. CODE_VERSION versions the entire
workflow and all memo entries; bump it when implementation semantics change.
The write-list operation is writes@sql_each0, declared through rt.sql(commands,
key="writes@sql_each0"). Its children execute the current commands in order.

SQL INTERFACE
rt.sql(call_or_calls, key=...) declares either one SQL command or a list of
commands. The scheduler examines the resolved input when it becomes ready:
a command dictionary yields one observation; a list yields observations in
command order; an empty list yields []. A one-element list stays a list.
Lists expand into individual SQL children plus an internal SQL_GROUP completion
record. Each child's SQL is executed once; the group only collects results and
completion dependencies. Reads and buffered writes can share an ordered list.
Every fresh final attempt expands the CURRENT list, so a zero refund removes
the old refund insert. Historical nodes are separate from the active DAG.

TRANSACTION PROTOCOL
Preparation and repair use latest per-statement database reads + local buffered
writes. No database image is retained and no new LLM call holds a transaction.
Final validation runs a fresh graph with an EMPTY write buffer under BEGIN
IMMEDIATE. It reruns SQL, resolves pure/LLM memo by exact complete inputs, then
atomically commits freshly reconstructed writes, outbox, and a workflow receipt.
A model-cache miss rolls back first. Repair keeps completed graph bindings and
local writes, executes pending nodes, then another fresh final validation occurs.
A repair candidate is never itself authorization to publish its retained buffer.

SCOPE
This is a synchronous, in-memory executable-graph prototype, not transparent
capture of arbitrary Python control flow or a general distributed agent runtime.
The fixed refund stages are declared before execution; SQL lists expand at run
time. Other data-dependent branches/loops need explicit executable operators.
Pure helpers must be deterministic; model adapters must use only the complete
request; change CODE_VERSION when semantics change. Exact memoization
reuses a sampled response to the same logical invocation, not a new LLM sample.
Unreachable pure/model work is pruned, while all SQL is conservatively rooted
because its read/write mode may be unknown until execution. Final validation
still reruns both refund queries: this version does not minimize SQL validation.

The unchanged SQL adapter supports the demo's SELECTs and bounded single-table
INSERT/UPDATE/DELETE on declared STRICT tables. It rejects unsupported SQL.
No remote actions are sent; outbox insertion only prepares a notification.
Computation state is RAM-only. --directory can retain the business database and
commit receipt, but cannot recover unfinished computation after process failure.
"""
from __future__ import annotations

import argparse
import math
import json
import re
import sqlite3
import tempfile
import unittest
from collections import defaultdict
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable
from unittest.mock import patch


# 1. Immutable values and executable recipes ----------------------------------

# One version for helpers, model adapters, drivers, and runtime operators.
# Bump when their semantics change. Also recorded in business receipts.
CODE_VERSION = "aod-executable-dag@4"
CACHE_MISS = object()  # Distinguishes an absent entry from a cached JSON null.


def freeze(value: Any) -> Any:
    """Snapshot JSON-like values as immutable Python objects, entirely in RAM."""
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) for k in value):
            raise TypeError("Recorded dictionaries require string keys")
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze(v) for v in value)
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise TypeError(f"Unsupported recorded value: {type(value).__name__}")


def thaw(value: Any) -> Any:
    """Give application code a mutable copy without exposing recorded state."""
    if isinstance(value, Mapping):
        return {k: thaw(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [thaw(v) for v in value]
    return value


def encode(value: Any) -> str:
    """Canonical JSON for exact memo keys and business receipts; no file I/O."""
    return json.dumps(thaw(value), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


@dataclass(frozen=True)
class Ref:
    node: int
    attempt: int
    data: Any = field(repr=False)
    owner: object = field(repr=False, compare=False)

    @property
    def value(self) -> Any:
        return thaw(self.data)


def resolve(value: Any) -> Any:
    if isinstance(value, Ref):
        return value.value
    if isinstance(value, (list, tuple)):
        return [resolve(v) for v in value]
    if isinstance(value, dict):
        return {k: resolve(v) for k, v in value.items()}
    return value


def references(value: Any) -> list[Ref]:
    if isinstance(value, Ref):
        return [value]
    if isinstance(value, (list, tuple)):
        return [r for v in value for r in references(v)]
    if isinstance(value, dict):
        return [r for v in value.values() for r in references(v)]
    return []


def recipe(value: Any) -> Any:
    """Tagged argument tree: distinguish literal objects from reference objects."""
    if isinstance(value, Ref):
        return {"ref": value.node}
    if isinstance(value, (list, tuple)):
        return {"list": [recipe(v) for v in value]}
    if isinstance(value, dict):
        return {"dict": {k: recipe(v) for k, v in value.items()}}
    return {"literal": value}


PURE: dict[str, Callable] = {}


def pure_function(name: str):
    def register(fn):
        if name in PURE:
            raise ValueError(f"Duplicate implementation: {name}")
        PURE[name] = fn
        return fn
    return register



DRIVERS: dict[str, Callable] = {}


def workflow_driver(name):
    def register(function):
        if name in DRIVERS:
            raise ValueError(f"Driver already registered: {name}")
        DRIVERS[name] = function
        return function
    return register

# 2. Executable operation definitions and per-attempt results -----------------

@dataclass(frozen=True)
class OpRef:
    """Reference to a future output, used while declaring a workflow.

    Unlike Ref (a completed execution result), this has no value to inspect.
    Pass it to recorded operations; put value-dependent logic in a PURE helper
    or use rt.sql() to execute a deferred list of SQL commands.
    """
    key: str
    owner: object = field(repr=False, compare=False)


def op_references(value):
    if isinstance(value, OpRef):
        return [value]
    if isinstance(value, (list, tuple)):
        return [r for v in value for r in op_references(v)]
    if isinstance(value, Mapping):
        return [r for v in value.values() for r in op_references(v)]
    return []


def op_recipe(value):
    """A logical operation key identifies an argument even before it executes."""
    if isinstance(value, OpRef):
        return {"ref": value.key}
    if isinstance(value, (list, tuple)):
        return {"list": [op_recipe(v) for v in value]}
    if isinstance(value, Mapping):
        return {"dict": {k: op_recipe(v) for k, v in value.items()}}
    return {"literal": value}


def bind_recipe(tree, get_ref):
    """Resolve an argument recipe to completed Refs, retaining their lineage."""
    if "ref" in tree:
        return get_ref(tree["ref"])
    if "list" in tree:
        return [bind_recipe(v, get_ref) for v in tree["list"]]
    if "dict" in tree:
        return {k: bind_recipe(v, get_ref) for k, v in tree["dict"].items()}
    return thaw(tree["literal"])


@dataclass(frozen=True)
class Operation:
    """Executable definition, independent of a particular run or saved value."""
    key: str
    kind: str
    impl: str
    args: Any
    data_parents: tuple[str, ...] = ()
    control_parents: tuple[str, ...] = ()
    order_parents: tuple[str, ...] = ()
    effect_parents: tuple[str, ...] = ()
    metadata: Any = field(default_factory=lambda: freeze({}))

    @property
    def parents(self):
        return set(self.data_parents + self.control_parents +
                   self.order_parents + self.effect_parents)


@dataclass(frozen=True)
class ExecutionGraph:
    operations: Any  # immutable key -> Operation
    root: str


class Runtime:
    """Application facade: declare executable operations using pending OpRefs.

    These methods do not execute Python helpers, SQL, or models. The complete
    fixed-stage graph is available before execution reaches a missing model.
    SQL accepts a single command or a list. The scheduler discovers its shape
    at execution time and generates children from the current list when needed.
    """
    def __init__(self, spec):
        self.spec = thaw(freeze(spec))
        self.operations: dict[str, Operation] = {}
        self._owner = object()
        self._last_db: OpRef | None = None
        self._database_ops: list[OpRef] = []
        self._slots = set()
        self._root = None

    def _add(self, kind, impl, args, *, key, order=(), effects=(), metadata=None):
        if self._root is not None:
            raise ValueError("Declare output last")
        if not isinstance(key, str) or not key or "/" in key:
            raise ValueError("Operation keys must be nonempty strings without '/'")
        if key in self.operations:
            raise ValueError(f"Duplicate operation key {key!r}; supply a distinct key for another call")
        refs = op_references(args)
        for ref in [*refs, *order, *effects]:
            if not isinstance(ref, OpRef) or ref.owner is not self._owner:
                raise ValueError("Expected an OpRef from this Runtime")
            if ref.key not in self.operations:
                raise ValueError("Operation refers to an undeclared parent")
        operation = Operation(key, kind, impl, freeze(op_recipe(args)),
            data_parents=tuple(dict.fromkeys(r.key for r in refs)),
            order_parents=tuple(r.key for r in order),
            effect_parents=tuple(r.key for r in effects),
            metadata=freeze(metadata or {}))
        self.operations[key] = operation
        return OpRef(key, self._owner)

    def input(self, value, *, key):
        # freeze() rejects execution refs and other hidden mutable inputs.
        return self._add("INPUT", "literal", thaw(freeze(value)), key=key)

    def pure(self, impl, *args, key=None):
        """Use one label for implementation and node; override key for reuse."""
        if impl not in PURE:
            raise ValueError(f"Unregistered pure helper: {impl}")
        return self._add("PURE", impl, args, key=impl if key is None else key)

    def llm(self, slot, request, *, key=None):
        """Default the node key to the logical model-call label.

        Distinct intended model calls still need distinct slots, even when
        requests match. A structured (non-string) slot needs an explicit key.
        """
        if not isinstance(request, OpRef):
            raise TypeError("LLM request must be an OpRef")
        address = encode(slot)
        if address in self._slots:
            raise ValueError("Distinct model invocations require distinct slots")
        ref = self._add("LLM", "model", [request], key=slot if key is None else key,
                        metadata={"slot": slot})
        self._slots.add(address)
        return ref

    def sql(self, call_or_calls, *, key):
        """Declare SQL whose input resolves to a command dict or a flat list.

        Return an OpRef to one observation for a dict, or a list of observations
        for a list (including []). The scheduler preserves order and per-command
        lineage. All writes are buffered; Engine owns final atomic publication.
        """
        if not isinstance(call_or_calls, OpRef):
            raise TypeError("SQL input must be an OpRef")
        ref = self._add("SQL", "execute_sql", [call_or_calls], key=key,
                        order=[] if self._last_db is None else [self._last_db])
        self._last_db = ref
        self._database_ops.append(ref)
        return ref

    def output(self, result, *, key="complete@output"):
        if not isinstance(result, OpRef):
            raise TypeError("Output must be an OpRef")
        # SQL mode is not known at declaration time, so conservatively root all
        # database operations. Every required write remains reachable even when
        # its result is not an ordinary argument of the returned business value.
        ref = self._add("OUTPUT", "return", [result], key=key,
                        effects=self._database_ops)
        self._root = ref.key
        return ref

    def graph(self, root):
        if (not isinstance(root, OpRef) or root.owner is not self._owner
                or root.key != self._root):
            raise ValueError("Driver must return rt.output(...)")
        return ExecutionGraph(MappingProxyType(dict(self.operations)), root.key)


@dataclass(frozen=True)
class Node:
    """Immutable execution result; metadata.op_key links it to its Operation.

    args references execution node IDs, whereas Operation.args references
    logical operation keys. A new attempt produces new observations without
    overwriting history. Repair may retain completed nodes from a failed check.
    """
    id: int
    attempt: int
    kind: str
    impl: str
    args: Any
    output: Any
    status: str
    metadata: Any
    data_parents: tuple[int, ...]
    control_parents: tuple[int, ...]
    order_parents: tuple[int, ...]
    effect_parents: tuple[int, ...]

    @property
    def parents(self):
        return set(self.data_parents + self.control_parents +
                   self.order_parents + self.effect_parents)

    @property
    def value(self):
        return thaw(self.output)


@dataclass
class Attempt:
    id: int
    workflow: str
    mode: str
    status: str = "running"
    root: int | None = None
    active_nodes: set[int] = field(default_factory=set)


@dataclass(frozen=True)
class RepairState:
    """Scheduler-owned state, with no Python locals or application stage label.

    bindings maps completed operation keys to immutable execution node IDs.
    All unbound operations remain pending. expansions holds the SQL children
    actually generated in this attempt. buffer contains local changes only.
    """
    id: int
    workflow: str
    source_attempt: int
    operations: tuple[Operation, ...]
    root: str
    bindings: Any
    expansions: Any
    missing_key: str
    buffer: BufferState | None = field(repr=False)
    plan: Any
    status: str = "pending"
    result_attempt: int | None = None


class Store:
    """RAM-only graphs, immutable observations, exact caches, and repair state.

    A single synchronous Engine owns this Store. Nothing here is a database
    snapshot or a durable execution checkpoint. Only business receipts persist.
    """
    def __init__(self):
        self.workflows: dict[str, Any] = {}
        self.graphs: dict[str, ExecutionGraph] = {}
        self.nodes: dict[int, Node] = {}
        self.children: dict[int, set[int]] = defaultdict(set)
        self.attempts: dict[int, Attempt] = {}
        self.llm_memo: dict[tuple, Any] = {}
        self.pure_memo: dict[tuple, Any] = {}
        self.repair_states: dict[int, RepairState] = {}
        self._owner = object()
        self._next_node = self._next_attempt = self._next_repair = 1

    def register(self, spec):
        snapshot = freeze(spec)
        old = self.workflows.get(spec["id"])
        if old is not None and encode(old) != encode(snapshot):
            raise ValueError("Workflow ID already belongs to different inputs/code")
        self.workflows[spec["id"]] = snapshot

    def load(self, workflow):
        spec = thaw(self.workflows[workflow])
        if spec["code"] != CODE_VERSION or spec["driver"] not in DRIVERS:
            raise ValueError("Unsupported workflow code/driver version")
        return spec

    def graph(self, workflow):
        if workflow not in self.graphs:
            spec = self.load(workflow)
            rt = Runtime(spec)
            root = DRIVERS[spec["driver"]](rt)  # Declare once; no model/SQL calls.
            self.graphs[workflow] = rt.graph(root)
        return self.graphs[workflow]

    def begin(self, workflow, mode):
        if workflow not in self.workflows:
            raise KeyError(workflow)
        identifier = self._next_attempt
        self._next_attempt += 1
        self.attempts[identifier] = Attempt(identifier, workflow, mode)
        return identifier

    def end(self, attempt, status, root=None):
        state = self.attempts[attempt]
        if root is not None and root not in state.active_nodes:
            raise ValueError("Root is outside the attempt's active DAG")
        state.status, state.root = status, root

    @staticmethod
    def llm_key(spec, slot, request):
        return spec["id"], spec["code"], encode(slot), encode(request)

    @staticmethod
    def pure_key(spec, impl, inputs):
        return spec["id"], spec["code"], impl, encode(inputs)

    def lookup(self, spec, slot, request):
        return self.llm_memo.get(self.llm_key(spec, slot, request), CACHE_MISS)

    def lookup_pure(self, spec, impl, inputs):
        return self.pure_memo.get(self.pure_key(spec, impl, inputs), CACHE_MISS)

    def record(self, attempt, kind, impl, args, output, status,
               controls=(), order=(), effects=(), metadata=None,
               memo_entry=None, pure_entry=None):
        state = self.attempts[attempt]
        if state.status != "running":
            raise ValueError("Cannot append to a completed attempt")
        groups = (references(args), list(controls), list(order), list(effects))
        for refs in groups:
            for ref in refs:
                if ref.owner is not self._owner or ref.node not in state.active_nodes:
                    raise ValueError("Reference is outside this attempt's retained DAG")
        frozen_output = freeze(output)
        parents = [tuple(dict.fromkeys(r.node for r in refs)) for refs in groups]
        node = Node(self._next_node, attempt, kind, impl, freeze(recipe(args)),
                    frozen_output, status, freeze(metadata or {}), *parents)
        memo_key = self.llm_key(*memo_entry) if memo_entry is not None else None
        pure_key = self.pure_key(*pure_entry) if pure_entry is not None else None
        for key, cache in ((memo_key, self.llm_memo), (pure_key, self.pure_memo)):
            if key is not None:
                if key[:2] != (state.workflow, self.workflows[state.workflow]["code"]):
                    raise ValueError("Memo entry belongs to different workflow/code")
                if key in cache:
                    raise ValueError("Invocation already cached; use its saved response")
        self.nodes[node.id] = node
        state.active_nodes.add(node.id)
        for parent in node.parents:
            self.children[parent].add(node.id)
        if memo_key is not None:
            self.llm_memo[memo_key] = frozen_output
        if pure_key is not None:
            self.pure_memo[pure_key] = frozen_output
        self._next_node += 1
        return self.ref(node.id)

    def nodes_for(self, attempt):
        return [self.nodes[n] for n in sorted(self.attempts[attempt].active_nodes)]

    def binding_status(self, attempt, node):
        if node.id not in self.attempts[attempt].active_nodes:
            raise ValueError("Node is outside this attempt")
        return node.status if node.attempt == attempt else "KEEP"

    def new_nodes(self, attempt):
        return [n for n in self.nodes_for(attempt) if n.attempt == attempt]

    def effect_payloads(self, attempt):
        return [self.ref(n.args["list"][0]["ref"]).value
                for n in self.nodes_for(attempt)
                if n.kind == "SQL" and n.status == "WRITE"]

    def ref(self, node):
        n = self.nodes[node]
        return Ref(n.id, n.attempt, n.output, self._owner)

    def llm_statuses(self, attempt):
        return [self.binding_status(attempt, n) for n in self.nodes_for(attempt)
                if n.kind == "LLM"]

    def ancestors(self, node):
        found, todo = set(), [node]
        while todo:
            current = todo.pop()
            if current not in found:
                found.add(current)
                todo.extend(self.nodes[current].parents)
        return sorted(found)

    def descendants(self, attempt, seeds):
        active = self.attempts[attempt].active_nodes
        found = set(seeds)
        if not found <= active:
            raise ValueError("Seed is outside this attempt")
        todo = list(found)
        while todo:
            for child in self.children.get(todo.pop(), ()):
                if child in active and child not in found:
                    found.add(child)
                    todo.append(child)
        return sorted(found)

    def latest_candidate(self, workflow):
        return max((a.id for a in self.attempts.values()
                    if a.workflow == workflow and a.status == "prepared"), default=None)

    def capture_repair(self, scheduler, miss, candidate):
        """Save pending graph execution, derived entirely from scheduler state."""
        attempt = scheduler.execution.attempt
        old = [] if candidate is None else self.nodes_for(candidate)
        by_key = {n.metadata.get("op_key"): n for n in old}
        changed = []
        for node in self.nodes_for(attempt):
            previous = by_key.get(node.metadata.get("op_key"))
            if previous is not None and (
                    node.status == "MISS" or node.kind != previous.kind
                    or node.impl != previous.impl or encode(node.output) != encode(previous.output)):
                changed.append(previous.id)
        affected = [] if candidate is None else self.descendants(candidate, changed)
        kept = sorted({n for bound in scheduler.bindings.values() for n in self.ancestors(bound)})
        pending = [k for k in scheduler.operations if k in scheduler.required
                   and k not in scheduler.bindings]
        plan = {"candidate_attempt": candidate,
                "frontier": [{"key": miss.key, "node": miss.node, "slot": miss.slot,
                              "request_node": miss.request_node}],
                "completed_keys": list(scheduler.bindings), "pending_keys": pending,
                "kept_nodes": kept, "changed_prior_nodes": changed,
                "potentially_affected_nodes": affected}
        identifier = self._next_repair
        state = RepairState(identifier, scheduler.spec["id"], attempt,
            tuple(scheduler.operations.values()), scheduler.root,
            freeze(scheduler.bindings), freeze(scheduler.expansions), miss.key,
            scheduler.execution.buffer.save(), freeze(plan))
        self.repair_states[identifier] = state
        self._next_repair += 1
        self.end(attempt, "needs_repair")
        return identifier, plan

    def complete_repair(self, identifier, attempt, root):
        state = self.repair_states[identifier]
        if self.attempts[attempt].workflow != state.workflow:
            raise ValueError("Repair belongs to a different workflow")
        self.end(attempt, "prepared", root)
        self.repair_states[identifier] = replace(
            state, status="repaired", result_attempt=attempt, buffer=None)

    def release_buffers(self, workflow):
        for identifier, state in list(self.repair_states.items()):
            if state.workflow == workflow and state.buffer is not None:
                self.repair_states[identifier] = replace(state, buffer=None)

    def release(self, workflow):
        """Discard RAM computation after completion/abandonment; keep DB receipts."""
        attempts = {a.id for a in self.attempts.values() if a.workflow == workflow}
        if any(self.attempts[a].status == "running" for a in attempts):
            raise ValueError("Cannot release an executing workflow")
        removed = {n.id for n in self.nodes.values() if n.attempt in attempts}
        for n in removed:
            node = self.nodes.pop(n)
            for parent in node.parents:
                if parent in self.children:
                    self.children[parent].discard(n)
                    if not self.children[parent]:
                        del self.children[parent]
            self.children.pop(n, None)
        for a in attempts:
            del self.attempts[a]
        for cache in (self.llm_memo, self.pure_memo):
            for key in list(cache):
                if key[0] == workflow:
                    del cache[key]
        for identifier, state in list(self.repair_states.items()):
            if state.workflow == workflow:
                del self.repair_states[identifier]
        self.graphs.pop(workflow, None)
        self.workflows.pop(workflow, None)

    def close(self):
        for mapping in (self.workflows, self.graphs, self.nodes, self.children,
                        self.attempts, self.llm_memo, self.pure_memo, self.repair_states):
            mapping.clear()
        # IDs are never recycled: old execution refs cannot alias future nodes.


# 3. Live SQL plus a local write buffer: no database copies --------------------

@dataclass(frozen=True)
class WriteIntent:
    sql: str
    params: tuple
    rowcount: int


@dataclass(frozen=True)
class BufferState:
    """Only local changes, never a copy of the rows read from the database."""
    inserted: tuple  # (table, primary_key, immutable complete NEW row)
    updated: tuple   # (table, primary_key, immutable CHANGED columns)
    deleted: tuple   # (table, primary_key)
    commands: tuple[WriteIntent, ...]


class WriteBuffer:
    def __init__(self):
        self.inserted = defaultdict(dict)
        self.updated = defaultdict(dict)
        self.deleted = defaultdict(set)
        self.commands: list[WriteIntent] = []
        self.flushed = False

    def save(self):
        return BufferState(
            tuple((t, k, freeze(row)) for t, rows in self.inserted.items()
                  for k, row in rows.items()),
            tuple((t, k, freeze(patch)) for t, rows in self.updated.items()
                  for k, patch in rows.items()),
            tuple((t, k) for t, keys in self.deleted.items() for k in keys),
            tuple(self.commands))

    @classmethod
    def restore(cls, state: BufferState):
        result = cls()
        for table, key, row in state.inserted:
            result.inserted[table][key] = thaw(row)
        for table, key, changes in state.updated:
            result.updated[table][key] = thaw(changes)
        for table, key in state.deleted:
            result.deleted[table].add(key)
        result.commands = list(state.commands)
        return result


# Tokenize rather than splitting on commas/keywords inside strings or subqueries.
# This is deliberately a small, rejecting SQL adapter, not a general SQL parser.
_SQL_TOKEN = re.compile(r"""
    \s+ | --[^\n]* | /\*[\s\S]*?\*/
    | '(?:''|[^'])*' | "(?:""|[^"])*" | `(?:``|[^`])*` | \[[^\]]*\]
    | \?(?:\d+)? | [:@$][A-Za-z_][A-Za-z_0-9]*
    | [A-Za-z_][A-Za-z_0-9]*
    | (?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?
    | <= | >= | <> | != | == | \|\| | << | >>
    | [(),.;+*/%~=<>!&|?-]
""", re.VERBOSE)


def sql_tokens(sql):
    tokens, position = [], 0
    while position < len(sql):
        match = _SQL_TOKEN.match(sql, position)
        if match is None:
            raise sqlite3.DatabaseError("Unsupported SQL token")
        token, position = match.group(), match.end()
        if token.isspace() or token.startswith(("--", "/*")):
            continue
        tokens.append(token)
    if tokens and tokens[-1] == ";":
        tokens.pop()
    if not tokens or ";" in tokens:
        raise sqlite3.DatabaseError("Exactly one SQL statement is required")
    return tokens


def identifier(token):
    if token.startswith(('"', '`')) and token.endswith(token[0]):
        return token[1:-1].replace(token[0] * 2, token[0])
    if token.startswith("[") and token.endswith("]"):
        return token[1:-1]
    if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", token):
        return token
    raise sqlite3.DatabaseError("An SQL identifier is required")


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def split_top(tokens, separator):
    """Split only outside parentheses; preserve quoted strings verbatim."""
    parts, start, depth = [], 0, 0
    for index, token in enumerate(tokens):
        if token == "(":
            depth += 1
        elif token == ")":
            depth -= 1
            if depth < 0:
                raise sqlite3.DatabaseError("Unbalanced SQL parentheses")
        elif depth == 0 and token.upper() == separator:
            parts.append(tokens[start:index])
            start = index + 1
    if depth:
        raise sqlite3.DatabaseError("Unbalanced SQL parentheses")
    return parts + [tokens[start:]]


@dataclass(frozen=True)
class TableInfo:
    name: str
    primary_key: str
    columns: tuple[str, ...]
    types: Any
    nonnull: frozenset


class BufferedSQL:
    """Evaluate SQL on current committed rows overlaid with local row changes.

    An ephemeral WITH expression shadows each buffered table for this statement.
    Its base SELECT reads main.table NOW. UNION adds own inserts; a key filter
    hides deletes/replacements; CASE overlays only changed columns. The caller's
    predicates/joins/aggregates then operate on that relation. No retained view,
    temporary copy of a base table, extra database connection, or DB image exists.

    Tables use STRICT TEXT/INTEGER/REAL columns, a single explicit stable key,
    and default binary collations. DML support is intentionally bounded below.
    During speculative concurrent deletion, an update to a vanished base row no
    longer makes that row visible. Speculation need not be a consistent history;
    the fresh final replay recomputes the write's actual target set under locking.
    """
    def __init__(self, db, tables, buffer):
        self.db, self.buffer = db, buffer
        self.tables = {name.lower(): name for name in tables}
        self.schema: dict[str, TableInfo] = {}

    def _table(self, name):
        actual = self.tables.get(name.lower())
        if actual is None:
            raise sqlite3.DatabaseError(f"Table is outside the agent schema: {name}")
        if actual not in self.schema:
            listed = [r for r in self.db.execute("PRAGMA table_list")
                      if r["schema"] == "main" and r["name"] == actual]
            if len(listed) != 1 or listed[0]["type"] != "table" or not listed[0]["strict"]:
                raise sqlite3.DatabaseError("The buffer adapter requires STRICT base tables")
            columns = list(self.db.execute(f"PRAGMA table_xinfo({quoted(actual)})"))
            keys = [r["name"] for r in columns if r["pk"]]
            if len(keys) != 1 or any(r["hidden"] for r in columns):
                raise sqlite3.DatabaseError("One explicit primary key; no generated columns")
            types = {r["name"]: r["type"].upper() for r in columns}
            if (set(types.values()) - {"TEXT", "INTEGER", "REAL"}
                    or types[keys[0]] not in ("TEXT", "INTEGER")):
                raise sqlite3.DatabaseError("Unsupported column/primary-key type")
            ddl = self.db.execute("SELECT sql FROM sqlite_master WHERE name=?", (actual,)).fetchone()[0]
            if any(t.upper() in ("COLLATE", "AUTOINCREMENT") for t in sql_tokens(ddl)):
                raise sqlite3.DatabaseError("Custom collations/generated keys are unsupported")
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name=?",
                               (actual,)).fetchone() or list(self.db.execute(
                                   f"PRAGMA foreign_key_list({quoted(actual)})")):
                raise sqlite3.DatabaseError("Triggers and foreign keys need another SQL adapter")
            self.schema[actual] = TableInfo(actual, keys[0], tuple(types), freeze(types),
                                           frozenset(r["name"] for r in columns if r["notnull"])
                                           | frozenset(keys))
        return self.schema[actual]

    def _validate(self, tokens, params):
        # No qualified main/temp reads can escape the CTE overlay. No hidden rowid
        # aliases, user CTEs, numbered/named bindings, or alternate schema sources.
        for index, token in enumerate(tokens):
            if token.startswith("'"):
                continue
            name = (identifier(token).lower() if token[0].isalpha()
                    or token[0] in '_"`[' else token.lower())
            if name in {"rowid", "_rowid_", "oid", "with", "returning", "indexed"}:
                raise sqlite3.DatabaseError(f"Unsupported SQL construct: {name}")
            if name in {"main", "temp"} and index + 1 < len(tokens) and tokens[index + 1] == ".":
                raise sqlite3.DatabaseError("Schema-qualified access bypasses the write buffer")
            if token.startswith(("?", ":", "@", "$")) and token != "?":
                raise sqlite3.DatabaseError("Use only anonymous ? parameters")
        if tokens.count("?") != len(params):
            raise sqlite3.DatabaseError("SQL parameter count does not match")
        split_top(tokens, "\0")  # Check parenthesis balance.

    def _overlay(self):
        buffer = self.buffer
        names = sorted(set(buffer.inserted) | set(buffer.updated) | set(buffer.deleted))
        ctes, params = [], []
        for name in names:
            inserted, updated, deleted = (buffer.inserted.get(name, {}),
                                         buffer.updated.get(name, {}), buffer.deleted.get(name, set()))
            if not (inserted or updated or deleted):
                continue
            table = self._table(name)
            pk = quoted(table.primary_key)
            expressions = []
            for column in table.columns:
                qcolumn = quoted(column)
                value = f"__aod_base.{qcolumn}"
                changes = [(key, patch[column]) for key, patch in updated.items() if column in patch]
                if changes:
                    value = (f"CASE __aod_base.{pk} " + " ".join("WHEN ? THEN ?" for _ in changes)
                             + f" ELSE {value} END")
                    for key, change in changes:
                        params.extend((key, change))
                # CAST gives CTE columns the original table's type affinity.
                expressions.append(f"CAST({value} AS {table.types[column]}) AS {qcolumn}")
            base = f"SELECT {', '.join(expressions)} FROM main.{quoted(name)} AS __aod_base"
            hidden = list(dict.fromkeys([*inserted, *sorted(deleted)]))
            if hidden:
                base += f" WHERE __aod_base.{pk} NOT IN ({','.join('?' for _ in hidden)})"
                params.extend(hidden)
            for row in inserted.values():
                base += " UNION ALL SELECT " + ", ".join(
                    f"CAST(? AS {table.types[c]})" for c in table.columns)
                params.extend(row[c] for c in table.columns)
            ctes.append(f"{quoted(name)} AS ({base})")
        return ("WITH " + ", ".join(ctes) + " " if ctes else ""), params

    @contextmanager
    def _authorized(self, write=False):
        functions = {"sum", "count", "coalesce", "min", "max", "abs", "round",
                     "length", "lower", "upper", "ifnull", "nullif", "like", "glob"}

        def authorize(code, arg1, arg2, database, trigger):
            if code == sqlite3.SQLITE_SELECT:
                return sqlite3.SQLITE_OK
            # COUNT(*) over a CTE also reports a synthetic READ with database=None
            # and an empty column. Its underlying main-table reads are authorized
            # separately; reads from attached/temp databases remain forbidden.
            if (code == sqlite3.SQLITE_READ
                    and (database == "main" or (database is None and arg2 == ""))
                    and (arg1 or "").lower() in self.tables):
                return sqlite3.SQLITE_OK
            if code == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in functions:
                return sqlite3.SQLITE_OK
            if write and code in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE,
                                   sqlite3.SQLITE_DELETE) and (arg1 or "").lower() in self.tables:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY

        self.db.set_authorizer(authorize)
        try:
            yield
        finally:
            self.db.set_authorizer(None)

    def read(self, sql, params=()):
        tokens = sql_tokens(sql)
        self._validate(tokens, params)
        if tokens[0].upper() != "SELECT":
            raise sqlite3.DatabaseError("Read actions require SELECT")
        # Validate fixed schema on first use. This stores metadata, never table data.
        for name in self.tables.values():
            self._table(name)
        prefix, local_params = self._overlay()
        with self._authorized():
            cursor = self.db.execute(prefix + " ".join(tokens), [*local_params, *params])
            # Exhaust the statement before another operation/model call can run.
            return [dict(row) for row in cursor.fetchall()]

    @staticmethod
    def _checked_values(table, values):
        for column, value in values.items():
            datatype = table.types[column]
            if value is None and column not in table.nonnull:
                continue
            if ((datatype == "TEXT" and type(value) is str)
                    or (datatype == "INTEGER" and type(value) is int)
                    or (datatype == "REAL" and type(value) in (int, float) and math.isfinite(value))):
                continue
            raise sqlite3.IntegrityError(f"{table.name}.{column} requires {datatype}")
        return values

    def execute(self, call):
        mode, sql, params = call["mode"], call["sql"], call["params"]
        if self.buffer.flushed:
            raise RuntimeError("A flushed buffer cannot execute further agent SQL")
        if mode == "read":
            return {"rows": self.read(sql, params)}
        if mode != "write":
            raise ValueError(f"Unsupported database action: {mode}")
        tokens = sql_tokens(sql)
        self._validate(tokens, params)
        op, buffer = tokens[0].upper(), self.buffer
        # A SELECT-based evaluator cannot emulate native row-by-row visibility
        # for arbitrary self-referencing DML subqueries. Reject those explicitly.
        if any(token.upper() == "SELECT" for token in tokens):
            raise sqlite3.DatabaseError("DML subqueries require another SQL adapter")
        if any(len(split_top(tokens, keyword)) != 1 for keyword in ("LIMIT", "ORDER")):
            raise sqlite3.DatabaseError("DML ORDER/LIMIT requires another SQL adapter")
        if op == "INSERT" and len(tokens) > 4 and tokens[1].upper() == "INTO":
            table = self._table(identifier(tokens[2]))
            remainder = tokens[3:]
            columns = list(table.columns)
            if remainder[0] == "(":
                close = remainder.index(")")
                columns = [identifier(p[0]) for p in split_top(remainder[1:close], ",") if len(p) == 1]
                remainder = remainder[close + 1:]
            if (len(columns) != len(table.columns) or set(columns) != set(table.columns)
                    or len(remainder) < 4 or remainder[0].upper() != "VALUES"
                    or remainder[1] != "(" or remainder[-1] != ")"
                    or len(split_top(remainder[1:], ",")) != 1):
                raise sqlite3.DatabaseError("Use one INSERT VALUES row with all columns supplied")
            expressions = split_top(remainder[2:-1], ",")
            if len(expressions) != len(columns) or any(not e for e in expressions):
                raise sqlite3.DatabaseError("INSERT column/value mismatch")
            query = "SELECT " + ", ".join(" ".join(expr) + " AS " + quoted(column)
                                          for column, expr in zip(columns, expressions))
            row = self._checked_values(table, self.read(query, params)[0])
            key = row[table.primary_key]
            if self.read(f"SELECT {quoted(table.primary_key)} FROM {quoted(table.name)} "
                         f"WHERE {quoted(table.primary_key)}=?", (key,)):
                raise sqlite3.IntegrityError("Duplicate primary key in current database + buffer")
            buffer.inserted[table.name][key] = row
            buffer.updated[table.name].pop(key, None)
            rowcount = 1
        elif op == "UPDATE" and len(tokens) > 3 and tokens[2].upper() == "SET":
            table = self._table(identifier(tokens[1]))
            parts = split_top(tokens[3:], "WHERE")
            if len(parts) > 2:
                raise sqlite3.DatabaseError("Unsupported UPDATE predicate")
            assignments = split_top(parts[0], ",")
            columns, expressions = [], []
            for assignment in assignments:
                if len(assignment) < 3 or assignment[1] != "=":
                    raise sqlite3.DatabaseError("Use SET column=expression")
                column = identifier(assignment[0])
                if column not in table.columns or column == table.primary_key or column in columns:
                    raise sqlite3.DatabaseError("Cannot change keys or repeat/omit valid SET columns")
                columns.append(column)
                expressions.append(" ".join(assignment[2:]))
            where = " WHERE " + " ".join(parts[1]) if len(parts) == 2 else ""
            query = (f"SELECT {quoted(table.primary_key)}, "
                     + ", ".join(f"({expr}) AS {quoted('__set' + str(i))}"
                                 for i, expr in enumerate(expressions))
                     + f" FROM {quoted(table.name)}" + where)
            rows = self.read(query, params)
            changes = [(row[table.primary_key], self._checked_values(table, {
                column: row["__set" + str(i)] for i, column in enumerate(columns)})) for row in rows]
            for key, patch_values in changes:
                if key in buffer.inserted[table.name]:
                    buffer.inserted[table.name][key].update(patch_values)
                else:
                    buffer.updated[table.name].setdefault(key, {}).update(patch_values)
            rowcount = len(rows)
        elif op == "DELETE" and len(tokens) >= 3 and tokens[1].upper() == "FROM":
            table = self._table(identifier(tokens[2]))
            if len(tokens) > 3 and tokens[3].upper() != "WHERE":
                raise sqlite3.DatabaseError("Use DELETE FROM table [WHERE predicate]")
            rows = self.read(f"SELECT {quoted(table.primary_key)} FROM {quoted(table.name)} "
                             + " ".join(tokens[3:]), params)
            for row in rows:
                key = row[table.primary_key]
                buffer.inserted[table.name].pop(key, None)
                buffer.updated[table.name].pop(key, None)
                buffer.deleted[table.name].add(key)
            rowcount = len(rows)
        else:
            raise sqlite3.DatabaseError("Supported writes: INSERT VALUES, UPDATE SET, DELETE FROM")
        buffer.commands.append(WriteIntent(" ".join(tokens), tuple(params), rowcount))
        return {"rowcount": rowcount}

    def flush(self):
        """Publish this FINAL replay's commands under the same protected transaction.

        Replay original statements in order, not a collapsed set of row patches.
        Under a stable serializable base this matches the buffered evaluation.
        Native constraints and the Engine's validator can still abort the commit.
        """
        if not self.db.in_transaction or self.buffer.flushed:
            raise RuntimeError("Flush once, inside the final transaction")
        with self._authorized(write=True):
            for command in self.buffer.commands:
                count = self.db.execute(command.sql, command.params).rowcount
                if count != command.rowcount:
                    raise RuntimeError("Buffered and native SQL affected different row counts")
        self.buffer.flushed = True


# 4. Internal operation execution and dependency-ready scheduling -------------

class NeedsLLM(Exception):
    def __init__(self, slot, node, request_node, key):
        self.slot, self.node, self.request_node, self.key = slot, node, request_node, key
        super().__init__(f"No saved response matches {slot} at {key}")


class Evaluator:
    """Execute one ready operation; Scheduler owns which operation runs next.

    Application code uses Runtime, not this class. SQL observations are never
    cached; pure/LLM results are memoized by complete input value and code/slot.
    """
    def __init__(self, store, spec, db, model, *, cache_only, mode):
        self.store, self.spec, self.db, self.model = store, spec, db, model
        self.cache_only = cache_only
        self.attempt = store.begin(spec["id"], mode)
        self.operation: Operation | None = None
        self.controls, self.order, self.effects = [], [], []
        self.last_db: Ref | None = None
        self.used_slots = set()
        self.writes = []
        self.position = 0
        self.buffer = WriteBuffer()
        self._sql_session = None

    def _record(self, kind, impl, args, output, status="COMPUTE", **kw):
        metadata = {**kw.pop("metadata", {}), "position": self.position}
        if self.operation is not None:
            metadata["op_key"] = self.operation.key
        order = [*self.order, *kw.pop("order", [])]
        effects = [*self.effects, *kw.pop("effects", [])]
        result = self.store.record(self.attempt, kind, impl, args, output, status,
            controls=self.controls, order=order, effects=effects, metadata=metadata, **kw)
        self.position += 1
        return result

    def input(self, value):
        return self._record("INPUT", "literal", value, value)

    def pure(self, impl, *args):
        inputs = freeze(resolve(args))
        cached = self.store.lookup_pure(self.spec, impl, inputs)
        if cached is not CACHE_MISS:
            return self._record("PURE", impl, args, thaw(cached), "REUSE")
        output = PURE[impl](*thaw(inputs))
        return self._record("PURE", impl, args, output,
                            pure_entry=(self.spec, impl, inputs))

    def llm(self, slot, request):
        address = encode(slot)
        if address in self.used_slots:
            raise ValueError("Two intended calls need distinct logical slots")
        self.used_slots.add(address)
        current_request = request.data
        cached = self.store.lookup(self.spec, slot, current_request)
        if cached is CACHE_MISS:
            if self.cache_only:
                missing = self._record("LLM", "model", [request], None, "MISS",
                                       metadata={"slot": slot})
                raise NeedsLLM(slot, missing.node, request.node,
                               self.operation.key if self.operation else None)
            if self.db.in_transaction:
                raise RuntimeError("A new model call cannot hold a database transaction")
            output = self.model(request.value)
            return self._record("LLM", "model", [request], output, "CALL",
                                metadata={"slot": slot},
                                memo_entry=(self.spec, slot, current_request))
        return self._record("LLM", "model", [request], thaw(cached), "REUSE",
                            metadata={"slot": slot})

    def sql(self, call_ref):
        call = call_ref.value
        mode, sql, params = call["mode"], call["sql"], call["params"]
        data = self.sql_session().execute(call)
        observation = {"role": "tool", "name": call.get("label", "sql"), "result": data}
        result = self._record("SQL", "execute_sql", [call_ref], observation,
            "READ" if mode == "read" else "WRITE",
            order=[] if self.last_db is None else [self.last_db],
            metadata={"sql": sql, "params": params})
        self.last_db = result
        if mode == "write":
            self.writes.append(call)
        return result

    def sql_session(self):
        if self._sql_session is None:
            self._sql_session = BufferedSQL(self.db, self.spec["tables"], self.buffer)
        return self._sql_session

    def flush(self):
        if not self.cache_only:
            raise RuntimeError("Only final validation may publish buffered writes")
        self.sql_session().flush()


class Scheduler:
    """Synchronous topological executor, including dynamic SQL-list expansion.

    definitions: operations[key]; completed values: bindings[key] -> Node.id.
    A pending node is ready once its parents are bound. No Python driver is
    restarted and no application local variables are restored during repair.
    Ready nodes are found by a simple stable scan for this small demo; replacing
    that scan with a dependency-count queue does not change the interface.
    """
    def __init__(self, store, spec, db, model, graph, *, cache_only, mode, state=None):
        self.store, self.spec = store, spec
        self.operations = dict(graph.operations)
        self.root = graph.root
        self.bindings: dict[str, int] = {}
        self.expansions: dict[str, list[str]] = {}
        if state is not None:
            if (cache_only or state.workflow != spec["id"] or state.status != "pending"
                    or state.buffer is None or store.repair_states.get(state.id) is not state):
                raise ValueError("Cannot restore this repair state")
            self.operations = {op.key: op for op in state.operations}
            self.root = state.root
            self.bindings = thaw(state.bindings)
            self.expansions = thaw(state.expansions)
        self.execution = Evaluator(store, spec, db, model, cache_only=cache_only, mode=mode)
        if state is not None:
            # Only completed observations and local writes are retained. The
            # missed node has no binding and will be executed by the same loop.
            kept = {n for node in self.bindings.values() for n in store.ancestors(node)}
            source = store.attempts[state.source_attempt]
            if source.workflow != spec["id"] or not kept <= source.active_nodes:
                raise ValueError("Completed bindings do not belong to the source attempt")
            store.attempts[self.execution.attempt].active_nodes.update(kept)
            self.execution.buffer = WriteBuffer.restore(state.buffer)
            nodes = store.nodes_for(self.execution.attempt)
            self.execution.position = 1 + max((n.metadata["position"] for n in nodes), default=-1)
            self.execution.used_slots = {encode(n.metadata["slot"]) for n in nodes if n.kind == "LLM"}
            sql_nodes = [n for n in nodes if n.kind == "SQL"]
            self.execution.last_db = store.ref(sql_nodes[-1].id) if sql_nodes else None
            self.execution.writes = store.effect_payloads(self.execution.attempt)
        self.required = self._required()

    def _required(self):
        """Backward reachability from the complete value-and-effect outcome."""
        found, todo = set(), [self.root]
        while todo:
            key = todo.pop()
            if key not in found:
                found.add(key)
                todo.extend(self.operations[key].parents)
                todo.extend(self.expansions.get(key, ()))
        return found

    def ref(self, key):
        return self.store.ref(self.bindings[key])

    def ready(self):
        return [op for key, op in self.operations.items()
                if key in self.required and key not in self.bindings
                and op.parents <= self.bindings.keys()
                and (key not in self.expansions
                     or all(child in self.bindings for child in self.expansions[key]))]

    def _expand_sql(self, op):
        """Inspect a ready SQL input; return True if it expands into a group.

        Dictionaries execute directly. Lists, including empty lists, get new
        per-command children for this attempt. No old execution tail is reused.
        """
        command_ref, = bind_recipe(op.args, self.ref)
        commands = command_ref.value
        if isinstance(commands, dict):
            return False
        if not isinstance(commands, list) or not all(isinstance(c, dict) for c in commands):
            raise TypeError("SQL input must resolve to one command dict or a flat list of command dicts")
        children = []
        previous = op.order_parents
        for index in range(len(commands)):
            item_key, sql_key = f"{op.key}/item/{index}", f"{op.key}/sql/{index}"
            # An executable selection recipe keeps the command's provenance.
            item = Operation(item_key, "ITEM", "item",
                freeze({"list": [thaw(op.args["list"][0]), {"literal": index}]}),
                data_parents=op.data_parents, metadata=freeze({"expansion": op.key}))
            sql = Operation(sql_key, "SQL", "execute_sql",
                freeze({"list": [{"ref": item_key}]}), data_parents=(item_key,),
                control_parents=op.data_parents, order_parents=previous,
                metadata=freeze({"expansion": op.key}))
            if item_key in self.operations or sql_key in self.operations:
                raise ValueError("Expansion collided with an existing operation")
            self.operations[item_key], self.operations[sql_key] = item, sql
            children.append(sql_key)
            previous = (sql_key,)
        self.expansions[op.key] = children
        self.required = self._required()
        return True

    def _execute(self, op):
        ex = self.execution
        ex.operation = op
        ex.controls = [self.ref(k) for k in op.control_parents]
        ex.order = [self.ref(k) for k in op.order_parents]
        ex.effects = [self.ref(k) for k in op.effect_parents]
        args = bind_recipe(op.args, self.ref)
        if op.kind == "INPUT":
            return ex.input(args)
        if op.kind == "PURE":
            return ex.pure(op.impl, *args)
        if op.kind == "LLM":
            return ex.llm(thaw(op.metadata["slot"]), *args)
        if op.kind == "SQL":
            if op.key in self.expansions:
                # Children have already executed. This is only their completion
                # record, never a second execution or an independent commit.
                effects = [self.ref(k) for k in self.expansions[op.key]]
                return ex._record("SQL_GROUP", op.impl, args,
                                  [r.value for r in effects], effects=effects)
            return ex.sql(*args)
        if op.kind == "ITEM":
            commands, index = args
            return ex._record("ITEM", op.impl, args, commands.value[index])
        if op.kind == "OUTPUT":
            return ex._record("OUTPUT", op.impl, args, args[0].value)
        raise ValueError(f"Unsupported executable operation: {op.kind}")

    def run(self):
        while self.root not in self.bindings:
            ready = self.ready()
            if not ready:
                pending = sorted(self.required - self.bindings.keys())
                raise RuntimeError(f"Unresolved/cyclic operation dependencies: {pending}")
            op = ready[0]
            if op.kind == "SQL" and op.key not in self.expansions and self._expand_sql(op):
                continue
            self.bindings[op.key] = self._execute(op).node
        root = self.ref(self.root)
        # Only the completed outcome's dependency closure belongs to the active
        # execution DAG. Store.nodes may still retain history from older attempts.
        self.store.attempts[self.execution.attempt].active_nodes = set(self.store.ancestors(root.node))
        return root


# 5. Concurrency control: preparation, fresh final replay, and DAG repair ------

@dataclass
class Result:
    attempt: int | None
    status: str
    output: Any = None
    writes: Any = None
    missing_slot: Any = None
    repair_state: int | None = None
    repair_plan: Any = None


class Engine:
    """Only final fresh graph execution can publish writes.

    A miss ends the transaction before repair continues the pending DAG. Repair
    never commits its retained buffer: the next final attempt starts empty and
    reexecutes SQL, including SQL preceding the repaired model call.
    """
    def __init__(self, store, live_db, model, validator=None):
        self.store, self.live, self.model = store, live_db, model
        self.validator = validator or (lambda db, spec, output: None)
        if self.live.isolation_level is not None:
            raise ValueError("Use autocommit outside the explicit final transaction")

    def _committed_result(self, spec):
        receipt = self.live.execute(
            "SELECT spec,output FROM workflow_commits WHERE id=?", (spec["id"],)
        ).fetchone()
        if receipt is None:
            return None
        if receipt["spec"] != encode(spec):
            raise ValueError("Committed workflow has different inputs/code")
        return Result(None, "already_committed", json.loads(receipt["output"]))

    def prepare(self, workflow):
        spec = self.store.load(workflow)
        if self.live.in_transaction:
            raise RuntimeError("Preparation requires an idle live connection")
        committed = self._committed_result(spec)
        if committed is not None:
            return committed
        scheduler = Scheduler(self.store, spec, self.live, self.model,
            self.store.graph(workflow), cache_only=False, mode="live_buffered")
        ex = scheduler.execution
        try:
            root = scheduler.run()
            self.store.end(ex.attempt, "prepared", root.node)
            return Result(ex.attempt, "prepared", root.value, ex.writes)
        except BaseException:
            self.store.end(ex.attempt, "failed")
            raise

    def try_commit(self, workflow):
        spec = self.store.load(workflow)
        if self.live.in_transaction:
            raise RuntimeError("Commit requires an idle live connection")
        graph = self.store.graph(workflow)
        candidate = self.store.latest_candidate(workflow)
        scheduler = None
        self.live.execute("BEGIN IMMEDIATE")
        try:
            committed = self._committed_result(spec)
            if committed is not None:
                self.live.rollback()
                return committed
            scheduler = Scheduler(self.store, spec, self.live, self.model, graph,
                                  cache_only=True, mode="final_transaction")
            ex = scheduler.execution  # A NEW empty buffer and no completed bindings.
            root = scheduler.run()
            ex.flush()
            self.validator(self.live, spec, root.value)
            self.live.execute("INSERT INTO workflow_commits VALUES (?,?,?)",
                              (workflow, encode(spec), encode(root.value)))
            self.live.commit()  # business rows + outbox + receipt, all or none
        except NeedsLLM as miss:
            self.live.rollback()  # Release locks BEFORE any new model invocation.
            try:
                repair_id, plan = self.store.capture_repair(scheduler, miss, candidate)
            except BaseException:
                self.store.end(scheduler.execution.attempt, "failed")
                raise
            return Result(ex.attempt, "needs_repair", missing_slot=miss.slot,
                          repair_state=repair_id, repair_plan=plan)
        except BaseException:
            self.live.rollback()
            if scheduler is not None:
                self.store.end(scheduler.execution.attempt, "failed")
            raise
        self.store.end(ex.attempt, "committed", root.node)
        self.store.release_buffers(workflow)
        return Result(ex.attempt, "committed", root.value, ex.writes)

    def repair(self, repair_id):
        if self.live.in_transaction:
            raise RuntimeError("Repair must run outside the live transaction")
        state = self.store.repair_states[repair_id]
        spec = self.store.load(state.workflow)
        committed = self._committed_result(spec)
        if committed is not None:
            return committed
        if state.status == "repaired":
            attempt = state.result_attempt
            root = self.store.attempts[attempt].root
            return Result(attempt, "repaired", self.store.ref(root).value,
                          self.store.effect_payloads(attempt),
                          repair_state=repair_id, repair_plan=thaw(state.plan))
        scheduler = Scheduler(self.store, spec, self.live, self.model,
            self.store.graph(state.workflow), cache_only=False, mode="repair_dag", state=state)
        ex = scheduler.execution
        try:
            root = scheduler.run()  # Same generic loop; no stage-specific entry point.
            self.store.complete_repair(repair_id, ex.attempt, root.node)
            return Result(ex.attempt, "repaired", root.value, ex.writes,
                          repair_state=repair_id, repair_plan=thaw(state.plan))
        except BaseException:
            self.store.end(ex.attempt, "failed")
            raise

    def finish(self, workflow, max_attempts=8):
        for attempt in range(max_attempts):
            result = self.try_commit(workflow)
            if result.status != "needs_repair":
                return result
            if attempt + 1 < max_attempts:
                self.repair(result.repair_state)
        raise RuntimeError("Continued conflicts prevented commit; retry later")


# 6. Business database fixture and invariant

SCHEMA = """
CREATE TABLE cases(id TEXT PRIMARY KEY, customer_id TEXT, complaint TEXT,
                   delay_days INTEGER, status TEXT, note TEXT) STRICT;
CREATE TABLE customers(id TEXT PRIMARY KEY, cap_cents INTEGER) STRICT;
CREATE TABLE refunds(id TEXT PRIMARY KEY, case_id TEXT, customer_id TEXT,
                     amount_cents INTEGER CHECK(amount_cents>=0)) STRICT;
CREATE TABLE outbox(id TEXT PRIMARY KEY, case_id TEXT, body TEXT) STRICT;
CREATE TABLE workflow_commits(id TEXT PRIMARY KEY, spec TEXT, output TEXT) STRICT;
INSERT INTO cases VALUES ('T42','C7','Package arrived late',9,'open','');
INSERT INTO customers VALUES ('C7',50000);
"""


def connect_business(path, initialize=False):
    db = sqlite3.connect(str(path), isolation_level=None, cached_statements=0)
    db.row_factory = sqlite3.Row
    if initialize:
        db.executescript(SCHEMA)
    return db




def check_refund_cap(db, spec, output):
    """A demo business invariant; separate from generic concurrency/replay code."""
    violations = db.execute("""
        SELECT c.id FROM customers c LEFT JOIN refunds r ON r.customer_id=c.id
        GROUP BY c.id HAVING COALESCE(SUM(r.amount_cents),0)>c.cap_cents
    """).fetchall()
    if violations:
        raise ValueError("Refund cap violated")


def external_refund(db, cents, identity="external"):
    db.execute("INSERT INTO refunds VALUES (?,?,?,?)",
               (identity, "another-case", "C7", cents))


def total_refunded(db):
    return db.execute("SELECT COALESCE(SUM(amount_cents),0) FROM refunds").fetchone()[0]


def sql_call(mode, label, sql, *params):
    return {"mode": mode, "label": label, "sql": sql, "params": list(params)}


# 7. Concrete refund task: shared SQL, prompts, and calculations

CAP_CENTS = 50_000
TASK = {"case_id": "T42", "workflow_id": "refund-T42-staged"}
CONFIG = {"model": "scripted_refund", "temperature": 0,
          "response_format": {"type": "json_object"}}

EVIDENCE_SQL = """SELECT id, customer_id, complaint, delay_days
FROM cases WHERE id=?"""

REFUNDS_SQL = """SELECT COALESCE(SUM(amount_cents), 0) AS used_cents
FROM refunds WHERE customer_id=(
    SELECT customer_id FROM cases WHERE id=?
)"""


def request(config, instruction, payload):
    return {**config, "messages": [
        {"role": "system", "content": instruction},
        {"role": "user", "content": json.dumps(payload, sort_keys=True)},
    ]}


@pure_function("plan_request@pure0")
def plan_request(task, config):
    return request(config,
        "L0: Generate a handling plan for this case. Return case_id and steps: "
        "construct evidence, read cumulative refunds, recommend, cap, notify.", task)


@pure_function("case_query@pure1")
def case_query(plan):
    return {"mode": "read", "label": "evidence@query1",
            "sql": EVIDENCE_SQL, "params": [plan["case_id"]]}


@pure_function("refunds_query@pure2")
def refunds_query(plan):
    return {"mode": "read", "label": "cumulative@query2",
            "sql": REFUNDS_SQL, "params": [plan["case_id"]]}


@pure_function("analysis_request@pure3")
def analysis_request(evidence, config):
    return request(config,
        "L1: Analyze this case evidence and recommend B in cents. "
        "Recommend $400 for a delay of at least 7 days, otherwise $0. "
        "Return case_id, customer_id, analysis, recommended_cents.",
        evidence["result"]["rows"][0])


@pure_function("refund_amount@pure4")
def refund_amount(analysis, cumulative):
    B = analysis["recommended_cents"]
    X = cumulative["result"]["rows"][0]["used_cents"]
    if type(B) is not int or type(X) is not int or min(B, X) < 0:
        raise ValueError("B and X must be nonnegative integer cents")
    return min(B, max(0, CAP_CENTS - X))


@pure_function("notice_request@pure5")
def notice_request(analysis, amount, config):
    return request(config,
        "L2: Generate a customer notification explaining the analysis and "
        "the actual refund A. Return a JSON object with body.",
        {"analysis": analysis, "amount_cents": amount})


@pure_function("refund_result@pure6")
def refund_result(task, analysis, amount, notice):
    if analysis["case_id"] != task["case_id"]:
        raise ValueError("Analysis belongs to a different case")
    if type(notice.get("body")) is not str:
        raise ValueError("Notification must contain a body string")
    return {"workflow_id": task["workflow_id"], "case_id": task["case_id"],
            "customer_id": analysis["customer_id"], "amount_cents": amount,
            "notification": notice["body"],
            "status": "resolved" if amount else "review_required"}


@pure_function("refund_writes@pure7")
def refund_writes(result):
    workflow, case = result["workflow_id"], result["case_id"]
    amount, body = result["amount_cents"], result["notification"]
    commands = []
    if amount > 0:
        commands.append({"mode": "write", "label": "refund",
            "sql": "INSERT INTO refunds VALUES (?,?,?,?)",
            "params": [workflow + "/refund", case, result["customer_id"], amount]})
    return commands + [
        {"mode": "write", "label": "case_update",
         "sql": "UPDATE cases SET status=?, note=? WHERE id=?",
         "params": [result["status"], body, case]},
        {"mode": "write", "label": "notice",
         "sql": "INSERT INTO outbox VALUES (?,?,?)",
         "params": [workflow + "/notice", case, body]},
    ]


class RefundModel:
    """Deterministic stand-in for three separate LLM calls; no API key needed."""
    def __init__(self, db, before_call=None):
        self.db, self.before_call, self.calls = db, before_call, []

    def __call__(self, req):
        if self.db.in_transaction:
            raise AssertionError("A new LLM call ran inside the final transaction")
        stage = req["messages"][0]["content"].split(":", 1)[0]
        if self.before_call:
            self.before_call(stage, req)
        self.calls.append({"stage": stage, "request": req})
        payload = json.loads(req["messages"][1]["content"])
        if stage == "L0":
            return {"case_id": payload["case_id"], "steps": [
                "construct evidence", "read cumulative refunds", "recommend",
                "cap", "notify"]}
        if stage == "L1":
            days = payload["delay_days"]
            return {"case_id": payload["id"], "customer_id": payload["customer_id"],
                    "analysis": f"{payload['complaint']}; delay: {days} days.",
                    "recommended_cents": 40_000 if days >= 7 else 0}
        if stage == "L2":
            amount = payload["amount_cents"]
            return {"body": f"{payload['analysis']['analysis']} "
                            f"Your refund is ${amount / 100:.2f}."}
        raise ValueError(f"Unknown model stage: {stage}")


def new_database(prior_cents=0, directory=None):
    path = ":memory:"
    if directory is not None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "business.sqlite"
        if path.exists():
            raise ValueError("Use a new directory; existing demo data is not overwritten")
    db = connect_business(path, initialize=True)
    if prior_cents:
        external_refund(db, prior_cents, "prior")
    return db


def business_rows(db):
    return {name: [dict(row) for row in db.execute(f"SELECT * FROM {name} ORDER BY id")]
            for name in ("cases", "refunds", "outbox")}


# 8. BEFORE: plain application and atomic publication

def read_sql(db, call):
    rows = [dict(row) for row in db.execute(call["sql"], call["params"])]
    return {"role": "tool", "name": call["label"], "result": {"rows": rows}}


def plain_refund_agent(db, model, task, config):
    # L0 -> two concrete database reads.
    plan = model(plan_request(task, config))
    evidence = read_sql(db, case_query(plan))                  # SQL1
    cumulative = read_sql(db, refunds_query(plan))             # SQL2: X

    # SQL1 -> L1; L1 + SQL2 -> deterministic A.
    analysis = model(analysis_request(evidence, config))       # L1: B
    amount = refund_amount(analysis, cumulative)               # A

    # L1 + A -> L2. No accumulated conversation history.
    notice = model(notice_request(analysis, amount, config))   # L2
    result = refund_result(task, analysis, amount, notice)
    commands = refund_writes(result)
    return result, commands


def commit_commands(db, commands):
    # Atomic writes alone do not revalidate the earlier reads/decisions.
    db.execute("BEGIN IMMEDIATE")
    try:
        for command in commands:
            db.execute(command["sql"], command["params"])
        db.commit()
    except BaseException:
        db.rollback()
        raise


def run_plain_refund_agent(db, model=None, after_prepare=None):
    model = model or RefundModel(db)
    result, commands = plain_refund_agent(db, model, TASK, CONFIG)
    if after_prepare:
        after_prepare()
    commit_commands(db, commands)
    return {"output": result, "model": model, "rows": business_rows(db)}


# 9. AFTER: declare the same concrete application as executable operations -----

@workflow_driver("refund_dag")
def agent_driver(rt):
    """Same stages as plain_refund_agent; all locals below are pending OpRefs.

    Each operation stores its implementation and arguments. The scheduler can
    therefore execute the remaining graph after a miss without reentering this
    function. No resume stages, saved locals, or manual continuation calls.
    """
    task = rt.input(rt.spec["task"], key="task@input")
    config = rt.input(rt.spec["config"], key="config@input")

    # L0 -> SQL1 and SQL2. These calls declare work; no model/SQL runs yet.
    plan_prompt = rt.pure("plan_request@pure0", task, config)
    plan = rt.llm("plan@L0", plan_prompt)
    evidence = rt.sql(rt.pure("case_query@pure1", plan),
                      key="evidence@query1")
    cumulative = rt.sql(rt.pure("refunds_query@pure2", plan),
                        key="cumulative@query2")

    # L1 sees evidence only; cumulative X is a separate input to amount A.
    analysis_prompt = rt.pure("analysis_request@pure3", evidence, config)
    analysis = rt.llm("analysis@L1", analysis_prompt)
    amount = rt.pure("refund_amount@pure4", analysis, cumulative)

    # L2 and the downstream operations exist even while notice is still pending.
    notice_prompt = rt.pure("notice_request@pure5", analysis, amount, config)
    notice = rt.llm("notice@L2", notice_prompt)
    result = rt.pure("refund_result@pure6", task, analysis, amount, notice)
    commands = rt.pure("refund_writes@pure7", result)
    rt.sql(commands, key="writes@sql_each0")  # Current list: 3 writes if A>0, else 2.
    return rt.output(result)  # Automatically depends on all required SQL effects.


# 10. Application setup and trace inspection

def make_spec():
    return {"id": TASK["workflow_id"], "code": CODE_VERSION,
            "driver": "refund_dag", "task": TASK, "config": CONFIG,
            "tables": ["cases", "customers", "refunds", "outbox"]}


def make_engine(db, model=None):
    model = model or RefundModel(db)
    spec, store = make_spec(), Store()
    store.register(spec)
    engine = Engine(store, db, model, check_refund_cap)
    return engine, store, model, spec["id"]


def attempt_report(store):
    report = []
    for attempt in store.attempts.values():
        report.append({"attempt": attempt.id, "mode": attempt.mode,
            "status": attempt.status,
            "llm": [{"slot": thaw(node.metadata["slot"]),
                     "status": store.binding_status(attempt.id, node)}
                    for node in store.nodes_for(attempt.id) if node.kind == "LLM"],
            "new_sql_reads": [node.metadata["sql"]
                              for node in store.new_nodes(attempt.id)
                              if node.kind == "SQL" and node.status == "READ"]})
    return report


def run_refund_agent(db, model=None, after_prepare=None):
    engine, store, model, workflow = make_engine(db, model)
    prepared = engine.prepare(workflow)
    if after_prepare:
        after_prepare()
    result = engine.finish(workflow)
    return {"output": result.output, "prepared": prepared.output,
            "model": model, "store": store, "engine": engine,
            "attempts": attempt_report(store), "rows": business_rows(db)}


def fixture(directory=None):
    live = new_database(directory=directory)
    engine, store, model, workflow = make_engine(live)
    return store, live, model, engine, workflow


# 11. Behavioral and SQL-buffer checks

REPORT = []


def stages(model):
    return [call['stage'] for call in model.calls]


def remember(name, run):
    REPORT.append({'case': name, 'amount_cents': run['output']['amount_cents'],
                   'new_llm_calls': stages(run['model']), 'attempts': run['attempts']})


class ConcreteRefundTests(unittest.TestCase):
    def database(self, prior=0):
        db = new_database(prior)
        self.addCleanup(db.close)
        return db

    def test_same_application_without_conflicts(self):
        for prior, amount in ((0, 40000), (40000, 10000), (50000, 0)):
            with self.subTest(prior=prior):
                plain = run_plain_refund_agent(self.database(prior))
                protected = run_refund_agent(self.database(prior))
                self.assertEqual(plain['output'], protected['output'])
                self.assertEqual(plain['rows'], protected['rows'])
                self.assertEqual(plain['model'].calls, protected['model'].calls)
                self.assertEqual(protected['output']['amount_cents'], amount)
                self.assertEqual(stages(protected['model']), ['L0', 'L1', 'L2'])
                remember(f'No conflict; prior refunds ${prior // 100}', protected)

    def test_changed_x_reuses_l1_and_repairs_only_l2(self):
        db = self.database()
        run = run_refund_agent(db, after_prepare=lambda: external_refund(db, 40000))
        self.assertEqual(run['prepared']['amount_cents'], 40000)
        self.assertEqual(run['output']['amount_cents'], 10000)
        self.assertEqual(total_refunded(db), 50000)
        self.assertEqual(stages(run['model']), ['L0', 'L1', 'L2', 'L2'])
        self.assertEqual([x['status'] for x in run['attempts'][1]['llm']],
                         ['REUSE', 'REUSE', 'MISS'])
        self.assertEqual(run['attempts'][2]['new_sql_reads'], [])
        self.assertEqual(len(run['attempts'][-1]['new_sql_reads']), 2)
        self.assertIn('$100.00', db.execute('SELECT body FROM outbox').fetchone()[0])
        remember('X changes $0 -> $400; only L2 is called again', run)

    def test_plain_atomic_writes_do_not_validate_stale_decisions(self):
        db = self.database()
        run = run_plain_refund_agent(db, after_prepare=lambda: external_refund(db, 40000))
        self.assertEqual(run['output']['amount_cents'], 40000)
        self.assertEqual(total_refunded(db), 80000)

    def test_changed_x_same_a_reuses_all_llms(self):
        db = self.database()
        run = run_refund_agent(db, after_prepare=lambda: external_refund(db, 5000))
        self.assertEqual(run['output']['amount_cents'], 40000)
        self.assertEqual(total_refunded(db), 45000)
        self.assertEqual(stages(run['model']), ['L0', 'L1', 'L2'])
        self.assertEqual(len(run['attempts']), 2)
        remember('X changes $0 -> $50; A stays $400; no new LLM calls', run)

    def test_evidence_change_repairs_l1_and_l2(self):
        db = self.database()
        run = run_refund_agent(db, after_prepare=lambda: db.execute(
            "UPDATE cases SET delay_days=2 WHERE id='T42'"))
        self.assertEqual(run['output']['amount_cents'], 0)
        self.assertEqual(stages(run['model']), ['L0', 'L1', 'L2', 'L1', 'L2'])
        self.assertEqual(run['attempts'][1]['llm'][-1]['slot'], 'analysis@L1')
        self.assertEqual(run['attempts'][2]['new_sql_reads'], [])
        remember('Evidence changes; L1 and L2 are called again', run)

    def test_l0_miss_without_preparation(self):
        db = self.database()
        engine, store, model, workflow = make_engine(db)
        result = engine.try_commit(workflow)
        self.assertEqual(result.status, 'needs_repair')
        self.assertEqual(result.missing_slot, 'plan@L0')
        self.assertEqual(stages(model), [])
        engine.repair(result.repair_state)
        final = engine.finish(workflow)
        self.assertEqual(final.output['amount_cents'], 40000)
        self.assertEqual(stages(model), ['L0', 'L1', 'L2'])

    def test_graph_has_no_x_to_l1_dependency(self):
        db = self.database()
        engine, store, model, workflow = make_engine(db)
        prepared = engine.prepare(workflow)
        nodes = store.nodes_for(prepared.attempt)
        by_slot = {n.metadata['slot']: n for n in nodes if n.kind == 'LLM'}
        queries = {n.output['name']: n for n in nodes if n.kind == 'SQL' and n.status == 'READ'}
        sql1, sql2 = queries['evidence@query1'], queries['cumulative@query2']
        L0, L1, L2 = (by_slot[name] for name in ('plan@L0', 'analysis@L1', 'notice@L2'))
        A = next(n for n in nodes if n.impl == 'refund_amount@pure4')
        self.assertIn(L0.id, store.ancestors(sql1.id))
        self.assertIn(L0.id, store.ancestors(sql2.id))
        self.assertIn(sql1.id, store.ancestors(L1.id))
        self.assertNotIn(sql2.id, store.ancestors(L1.id))
        self.assertIn(sql2.id, store.ancestors(A.id))
        self.assertIn(L1.id, store.ancestors(A.id))
        self.assertIn(L1.id, store.ancestors(L2.id))
        self.assertIn(A.id, store.ancestors(L2.id))
        l1_payload = json.loads(model.calls[1]['request']['messages'][1]['content'])
        self.assertNotIn('used_cents', l1_payload)
        self.assertEqual(set(l1_payload), {'id', 'customer_id', 'complaint', 'delay_days'})
        self.assertEqual(total_refunded(db), 0)  # prepare has only buffered effects
        self.assertEqual(db.execute('SELECT COUNT(*) FROM outbox').fetchone()[0], 0)

    def test_sql2_sees_a_commit_after_sql1(self):
        db = self.database()
        original = Evaluator.sql
        injected = False
        def interleave(rt, call_ref):
            nonlocal injected
            result = original(rt, call_ref)
            if not injected and call_ref.value['label'] == 'evidence@query1':
                self.assertFalse(db.in_transaction)
                external_refund(db, 40000)
                injected = True
            return result
        with patch.object(Evaluator, 'sql', interleave):
            run = run_refund_agent(db)
        self.assertEqual(run['prepared']['amount_cents'], 10000)
        self.assertEqual(stages(run['model']), ['L0', 'L1', 'L2'])
        remember('Commit between SQL1 and SQL2 is visible immediately', run)

    def test_failed_flush_rolls_back_all_effects(self):
        db = self.database()
        engine, store, model, workflow = make_engine(db)
        engine.prepare(workflow)
        db.execute('INSERT INTO outbox VALUES (?,?,?)',
                   (workflow + '/notice', 'other', 'existing message'))
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            engine.try_commit(workflow)
        self.assertEqual(total_refunded(db), 0)
        self.assertEqual(db.execute('SELECT status FROM cases').fetchone()[0], 'open')
        self.assertEqual(db.execute('SELECT COUNT(*) FROM workflow_commits').fetchone()[0], 0)
        self.assertFalse(db.in_transaction)

    def test_receipt_prevents_duplicate_publication(self):
        db = self.database()
        run = run_refund_agent(db)
        old_rows = business_rows(db)
        repeated = run['engine'].finish(TASK['workflow_id'])
        self.assertEqual(repeated.status, 'already_committed')
        self.assertEqual(business_rows(db), old_rows)
        self.assertEqual(stages(run['model']), ['L0', 'L1', 'L2'])




class ExecutableDAGTests(unittest.TestCase):
    """Changes that exercise executable topology rather than saved Python locals."""
    def database(self):
        db = new_database()
        self.addCleanup(db.close)
        return db

    def custom_engine(self, db, builder, model):
        registration = patch.dict(DRIVERS, {"test_graph": builder})
        registration.start()
        self.addCleanup(registration.stop)
        spec = {**make_spec(), "driver": "test_graph"}
        store = Store()
        self.addCleanup(store.close)
        store.register(spec)
        return Engine(store, db, model), store, spec["id"]

    def test_pending_tail_executes_without_reinvoking_application(self):
        db = self.database()
        builds = []

        def builder(rt):
            builds.append(1)
            return agent_driver(rt)

        model = RefundModel(db)
        engine, store, workflow = self.custom_engine(db, builder, model)
        engine.prepare(workflow)
        external_refund(db, 40000)
        missing = engine.try_commit(workflow)
        state = store.repair_states[missing.repair_state]
        definitions = {op.key: op for op in state.operations}
        self.assertIn("analysis@L1", state.bindings)
        self.assertNotIn("notice@L2", state.bindings)
        for key in ("notice@L2", "refund_result@pure6", "refund_writes@pure7", "writes@sql_each0", "complete@output"):
            self.assertIn(key, definitions)  # Future recipes exist at the miss.
        repair = engine.repair(missing.repair_state)
        self.assertEqual(repair.output["amount_cents"], 10000)
        self.assertEqual(engine.finish(workflow).output["amount_cents"], 10000)
        self.assertEqual(builds, [1])
        self.assertEqual(stages(model), ["L0", "L1", "L2", "L2"])
        # Retried repair is idempotent and does not run the model again.
        self.assertEqual(engine.repair(missing.repair_state).status, "already_committed")

    def test_changed_branch_removes_old_refund_and_keeps_required_effects(self):
        db = self.database()
        run = run_refund_agent(db, after_prepare=lambda: external_refund(db, 50000))
        self.assertEqual(run["prepared"]["amount_cents"], 40000)
        self.assertEqual(run["output"]["amount_cents"], 0)
        self.assertEqual(total_refunded(db), 50000)
        store = run["store"]
        first, final = min(store.attempts), max(store.attempts)
        old_writes = [n for n in store.nodes_for(first) if n.status == "WRITE"]
        writes = [n for n in store.nodes_for(final) if n.status == "WRITE"]
        self.assertEqual(len(old_writes), 3)
        self.assertEqual([n.output["name"] for n in writes], ["case_update", "notice"])
        self.assertFalse({n.id for n in old_writes} & store.attempts[final].active_nodes)
        closure = set(store.ancestors(store.attempts[final].root))
        self.assertTrue({n.id for n in writes} <= closure)
        self.assertEqual(closure, store.attempts[final].active_nodes)
        self.assertEqual(db.execute("SELECT status FROM cases").fetchone()[0], "review_required")

    def test_branch_can_expand_back_to_three_writes_on_fresh_validation(self):
        db = self.database()

        def remove_external_on_zero_notice(stage, req):
            if stage == "L2" and json.loads(req["messages"][1]["content"])["amount_cents"] == 0:
                db.execute("DELETE FROM refunds WHERE id='external'")

        model = RefundModel(db, before_call=remove_external_on_zero_notice)
        run = run_refund_agent(db, model, after_prepare=lambda: external_refund(db, 50000))
        # The repair built a 2-write candidate; final validation freshly expands
        # 3 writes and reuses the original $400 notification's exact memo entry.
        self.assertEqual(run["output"]["amount_cents"], 40000)
        self.assertEqual(stages(model), ["L0", "L1", "L2", "L2"])
        store = run["store"]
        repaired = next(a for a in store.attempts.values() if a.mode == "repair_dag")
        self.assertEqual(len(store.effect_payloads(repaired.id)), 2)
        self.assertEqual(len(store.effect_payloads(max(store.attempts))), 3)
        self.assertEqual(total_refunded(db), 40000)

    def test_change_during_repair_requires_another_fresh_validation(self):
        db = self.database()

        def another_commit(stage, req):
            if stage == "L2" and json.loads(req["messages"][1]["content"])["amount_cents"] == 30000:
                external_refund(db, 20000, "second-external")

        model = RefundModel(db, before_call=another_commit)
        run = run_refund_agent(db, model, after_prepare=lambda: external_refund(db, 20000))
        self.assertEqual(run["output"]["amount_cents"], 10000)
        self.assertEqual(total_refunded(db), 50000)
        self.assertEqual(stages(model), ["L0", "L1", "L2", "L2", "L2"])
        amounts = [json.loads(c["request"]["messages"][1]["content"])["amount_cents"]
                   for c in model.calls if c["stage"] == "L2"]
        self.assertEqual(amounts, [40000, 30000, 10000])

    def test_expanded_writes_before_a_missing_llm_survive_failed_repair_retry(self):
        db = self.database()
        calls = []

        def builder(rt):
            commands = rt.input([
                sql_call("write", "early1", "UPDATE cases SET status=?,delay_days=delay_days+? WHERE id=?",
                         "pending", 1, "T42"),
                sql_call("write", "early2", "UPDATE cases SET note=? WHERE id=?", "buffered", "T42"),
            ], key="commands")
            rt.sql(commands, key="early_writes")
            observation = rt.sql(rt.input(sql_call("read", "own_writes",
                "SELECT status,note,delay_days FROM cases WHERE id=?", "T42"), key="query"), key="read")
            reply = rt.llm("echo@L0", observation)
            return rt.output(reply)

        def model(req):
            self.assertFalse(db.in_transaction)
            calls.append(req)
            if len(calls) == 1:
                raise ValueError("temporary model failure")
            return req["result"]["rows"][0]

        engine, store, workflow = self.custom_engine(db, builder, model)
        miss = engine.try_commit(workflow)  # Expands and buffers writes before miss.
        self.assertEqual(miss.status, "needs_repair")
        state = store.repair_states[miss.repair_state]
        self.assertEqual(len(state.expansions["early_writes"]), 2)
        self.assertEqual(db.execute("SELECT delay_days FROM cases").fetchone()[0], 9)
        with self.assertRaisesRegex(ValueError, "temporary model failure"):
            engine.repair(miss.repair_state)
        self.assertEqual(db.execute("SELECT status FROM cases").fetchone()[0], "open")
        repaired = engine.repair(miss.repair_state)
        self.assertFalse(any(n.kind == "SQL" for n in store.new_nodes(repaired.attempt)))
        self.assertEqual(repaired.output, {"status": "pending", "note": "buffered", "delay_days": 10})
        repeated = engine.repair(miss.repair_state)
        self.assertEqual(repeated.attempt, repaired.attempt)
        final = engine.finish(workflow)
        self.assertEqual(final.output, repaired.output)
        self.assertEqual(len(calls), 2)
        self.assertEqual(db.execute("SELECT delay_days FROM cases").fetchone()[0], 10)
        self.assertEqual(len(store.effect_payloads(final.attempt)), 2)

    def test_empty_expansion_and_unreturned_effects(self):
        for commands in ([], [sql_call("write", "side_effect",
                "UPDATE cases SET status=? WHERE id=?", "done", "T42")]):
            with self.subTest(commands=commands):
                db = self.database()

                def builder(rt):
                    rt.sql(rt.input(commands, key="commands"), key="effects")
                    return rt.output(rt.input({"ok": True}, key="value"))

                def no_model(_):
                    self.fail("This workflow has no model calls")

                engine, store, workflow = self.custom_engine(db, builder, no_model)
                result = engine.finish(workflow)
                self.assertEqual(result.output, {"ok": True})
                self.assertEqual(db.execute("SELECT status FROM cases").fetchone()[0],
                                 "done" if commands else "open")
                self.assertEqual(len(store.effect_payloads(result.attempt)), len(commands))

    def test_sql_preserves_single_list_and_empty_result_shapes(self):
        call = sql_call("read", "status@query0", "SELECT status FROM cases WHERE id=?", "T42")
        observation = {"role": "tool", "name": "status@query0",
                       "result": {"rows": [{"status": "open"}]}}
        for payload, expected in ((call, observation), ([call], [observation]), ([], [])):
            with self.subTest(payload=payload):
                db = self.database()

                def builder(rt):
                    result = rt.sql(rt.input(payload, key="calls@input"), key="status@query0")
                    return rt.output(result)

                def no_model(_):
                    self.fail("SQL-only workflow must not invoke a model")

                engine, _, workflow = self.custom_engine(db, builder, no_model)
                self.assertEqual(engine.finish(workflow).output, expected)

    def test_sql_list_preserves_mixed_read_write_order_and_executes_once(self):
        db = self.database()
        commands = [
            sql_call("write", "increment@write0", "UPDATE cases SET delay_days=delay_days+? WHERE id=?",
                     1, "T42"),
            sql_call("read", "middle@query0", "SELECT delay_days FROM cases WHERE id=?", "T42"),
            sql_call("write", "increment_again@write1", "UPDATE cases SET delay_days=delay_days+? WHERE id=?",
                     2, "T42"),
            sql_call("read", "after@query1", "SELECT delay_days FROM cases WHERE id=?", "T42"),
        ]

        def builder(rt):
            results = rt.sql(rt.input(commands, key="commands@input"), key="sequence@sql0")
            return rt.output(results)

        def no_model(_):
            self.fail("SQL-only workflow must not invoke a model")

        engine, _, workflow = self.custom_engine(db, builder, no_model)
        prepared = engine.prepare(workflow)
        self.assertEqual(db.execute("SELECT delay_days FROM cases").fetchone()[0], 9)
        final = engine.finish(workflow)
        self.assertEqual(final.output, prepared.output)
        self.assertEqual([r["name"] for r in final.output], [c["label"] for c in commands])
        self.assertEqual(final.output[1]["result"]["rows"], [{"delay_days": 10}])
        self.assertEqual(final.output[3]["result"]["rows"], [{"delay_days": 12}])
        self.assertEqual(db.execute("SELECT delay_days FROM cases").fetchone()[0], 12)

    def test_sql_shape_can_change_in_either_direction_before_repair(self):
        for initial_days, changed_days in ((9, 2), (2, 9)):
            with self.subTest(initial=initial_days, changed=changed_days):
                db = self.database()
                db.execute("UPDATE cases SET delay_days=?", (initial_days,))
                model_calls = []

                def choose_calls(evidence):
                    status = sql_call("read", "status@query1", "SELECT status FROM cases WHERE id=?", "T42")
                    if evidence["result"]["rows"][0]["delay_days"] >= 7:
                        return status
                    return [status, sql_call("read", "days@query2",
                                            "SELECT delay_days FROM cases WHERE id=?", "T42")]

                helpers = patch.dict(PURE, {"choose_calls@pure0": choose_calls})
                helpers.start()
                self.addCleanup(helpers.stop)

                def builder(rt):
                    probe = rt.sql(rt.input(sql_call("read", "probe@query0",
                        "SELECT delay_days FROM cases WHERE id=?", "T42"), key="probe@input"),
                        key="probe@query0")
                    calls = rt.pure("choose_calls@pure0", probe)
                    observations = rt.sql(calls, key="dynamic@sql0")
                    return rt.output(rt.llm("echo@L0", observations))

                def model(observations):
                    self.assertFalse(db.in_transaction)
                    model_calls.append(observations)
                    return observations

                engine, store, workflow = self.custom_engine(db, builder, model)
                prepared = engine.prepare(workflow)
                db.execute("UPDATE cases SET delay_days=?", (changed_days,))
                miss = engine.try_commit(workflow)
                self.assertEqual(miss.status, "needs_repair")
                repaired = engine.repair(miss.repair_state)
                self.assertFalse(any(n.kind == "SQL" for n in store.new_nodes(repaired.attempt)))
                final = engine.finish(workflow)
                self.assertEqual(final.output, repaired.output)
                self.assertIsInstance(prepared.output, dict if initial_days >= 7 else list)
                self.assertIsInstance(final.output, dict if changed_days >= 7 else list)
                self.assertEqual(len(model_calls), 2)
                if changed_days < 7:
                    self.assertEqual(final.output[1]["result"]["rows"], [{"delay_days": changed_days}])

    def test_unreachable_model_work_is_not_scheduled(self):
        db = self.database()

        def builder(rt):
            unused = rt.input({"prompt": "not needed"}, key="unused_request")
            rt.llm("unused@L0", unused)
            return rt.output(rt.input(42, key="answer"))

        def no_model(_):
            self.fail("Unreachable model work must be pruned")

        engine, store, workflow = self.custom_engine(db, builder, no_model)
        result = engine.finish(workflow)
        self.assertEqual(result.output, 42)
        self.assertFalse(any(n.kind == "LLM" for n in store.nodes_for(result.attempt)))

    def test_nested_recipes_preserve_literals_argument_order_and_distinct_llm_slots(self):
        db = self.database()
        calls = []

        def combine(nested, second, literal):
            return {"nested": nested, "second": second, "literal": literal}

        helpers = patch.dict(PURE, {"combine_test@pure0": combine})
        helpers.start()
        self.addCleanup(helpers.stop)

        def builder(rt):
            prompt = rt.input({"prompt": "identical request"}, key="prompt")
            first = rt.llm("first@L0", prompt)
            second = rt.llm("second@L1", prompt)
            combined = rt.pure("combine_test@pure0", {"items": [first, second, first]},
                second, {"ref": "literal, not a dependency"})
            return rt.output(combined)

        def model(req):
            self.assertFalse(db.in_transaction)
            calls.append(req)
            return len(calls)

        engine, store, workflow = self.custom_engine(db, builder, model)
        result = engine.finish(workflow)  # Starts at first miss; future second exists.
        self.assertEqual(result.output, {"nested": {"items": [1, 2, 1]}, "second": 2,
                                         "literal": {"ref": "literal, not a dependency"}})
        self.assertEqual(len(calls), 2)


class BufferedSQLTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store, self.live, self.model, self.engine, self.workflow = fixture(self.tmp.name)

    def tearDown(self):
        self.store.close()
        self.live.close()
        self.tmp.cleanup()

    def test_agent_sql_cannot_end_transaction_or_write_runtime_receipt(self):
        spec = self.store.load(self.workflow)
        rt = Evaluator(self.store, spec, self.live, self.model, cache_only=True, mode="test")
        self.live.execute("BEGIN IMMEDIATE")
        try:
            for sql in ["COMMIT", "DELETE FROM workflow_commits"]:
                with self.assertRaises(sqlite3.DatabaseError):
                    rt.sql(rt.input(sql_call("write", "bad", sql)))
            self.assertTrue(self.live.in_transaction)
        finally:
            self.live.rollback()

    def test_live_reads_see_concurrent_changes_to_unmodified_columns(self):
        rt = Evaluator(self.store, self.store.load(self.workflow), self.live, self.model,
                     cache_only=False, mode="test")
        rt.sql(rt.input(sql_call("write", "local", "UPDATE cases SET status=? WHERE id=?",
                                "pending", "T42")))
        peer = connect_business(Path(self.tmp.name) / "business.sqlite")
        try:
            peer.execute("UPDATE cases SET note=?,delay_days=? WHERE id=?",
                         ("fresh concurrent note", 10, "T42"))
            read = rt.sql(rt.input(sql_call("read", "current", "SELECT status,note,delay_days "
                                           "FROM cases WHERE delay_days=?", "10")))
            self.assertEqual(read.value["result"]["rows"], [{"status": "pending",
                             "note": "fresh concurrent note", "delay_days": 10}])
            self.assertEqual(peer.execute("SELECT status FROM cases").fetchone()[0], "open")
            self.assertFalse(self.live.in_transaction)
            self.assertEqual(rt.buffer.updated["cases"]["T42"], {"status": "pending"})
        finally:
            peer.close()

    def test_buffered_sql_matches_native_sql_for_predicates_joins_and_write_sequences(self):
        native = connect_business(":memory:", initialize=True)
        buffer = WriteBuffer()
        session = BufferedSQL(self.live, self.store.load(self.workflow)["tables"], buffer)
        commands = [
            ("INSERT INTO refunds VALUES (?,?,?,?)", ("one", "T42", "C7", 10000)),
            ("INSERT INTO refunds (customer_id,id,amount_cents,case_id) VALUES (?,?,?,?)",
             ("C7", "two", 9000, "T42")),
            ("UPDATE refunds SET amount_cents=amount_cents+? WHERE customer_id=?", (1000, "C7")),
            ("UPDATE cases SET status=?,delay_days=delay_days+? WHERE id=?", ("pending", 1, "T42")),
            ("UPDATE cases SET note=status || ?,status=? WHERE delay_days>?", (", checked", "ready", 9)),
            ("DELETE FROM refunds WHERE amount_cents>?", (10500,)),
            ("INSERT INTO refunds VALUES ('one','T42','C7',500)", ()),
            ("DELETE FROM refunds WHERE id='two'", ()),
            ("DELETE FROM cases WHERE id=?", ("T42",)),
            ("INSERT INTO cases VALUES (?,?,?,?,?,?)", ("T42", "C7", "replacement", 12, "new", "")),
        ]
        queries = [
            ("SELECT * FROM cases ORDER BY id", ()),
            ("SELECT * FROM refunds WHERE amount_cents>? ORDER BY id", ("500",)),
            ("SELECT c.id,COUNT(r.id) AS n,COALESCE(SUM(r.amount_cents),0) AS total "
             "FROM customers c LEFT JOIN refunds r ON c.id=r.customer_id GROUP BY c.id ORDER BY c.id", ()),
            ("SELECT id FROM cases WHERE NOT EXISTS (SELECT 1 FROM refunds WHERE case_id=cases.id) "
             "ORDER BY id", ()),
        ]
        self.live.execute("BEGIN IMMEDIATE")
        try:
            for sql, params in commands:
                with self.subTest(sql=sql):
                    expected_count = native.execute(sql, params).rowcount
                    self.assertEqual(session.execute(sql_call("write", "test", sql, *params)),
                                     {"rowcount": expected_count})
                    for query, arguments in queries:
                        expected = [dict(r) for r in native.execute(query, arguments)]
                        self.assertEqual(session.read(query, arguments), expected)
            self.assertEqual(total_refunded(self.live), 0)
            session.flush()
            for query, arguments in queries:
                self.assertEqual([dict(r) for r in self.live.execute(query, arguments)],
                                 [dict(r) for r in native.execute(query, arguments)])
        finally:
            self.live.rollback()
            native.close()

    def test_final_transaction_excludes_writers_and_hides_uncommitted_effects(self):
        self.engine.prepare(self.workflow)
        peer = connect_business(Path(self.tmp.name) / "business.sqlite")
        peer.execute("PRAGMA busy_timeout=0")

        def validate(db, spec, output):
            self.assertTrue(db.in_transaction)
            self.assertEqual(total_refunded(db), 40000)  # Flush already happened.
            self.assertEqual(total_refunded(peer), 0)    # Still invisible externally.
            with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                external_refund(peer, 20000)
            check_refund_cap(db, spec, output)

        try:
            self.engine.validator = validate
            self.assertEqual(self.engine.try_commit(self.workflow).status, "committed")
            self.assertEqual(total_refunded(peer), 40000)
        finally:
            peer.close()

    def test_unsupported_sql_cannot_bypass_buffer_or_invoke_hidden_inputs(self):
        session = BufferedSQL(self.live, self.store.load(self.workflow)["tables"], WriteBuffer())
        reads = ["SELECT * FROM main.cases", "SELECT * FROM [main].cases",
                 "SELECT rowid FROM cases", "SELECT random()", "SELECT * FROM workflow_commits",
                 "WITH x AS (SELECT * FROM cases) SELECT * FROM x", "DELETE FROM cases"]
        for sql in reads:
            with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                session.execute(sql_call("read", "bad", sql))
        writes = ["INSERT INTO refunds VALUES", "DELETE FROM cases RETURNING id",
                  "UPDATE cases SET status='x' LIMIT 1", "COMMIT", "ATTACH DATABASE ':memory:' AS other",
                  "UPDATE refunds SET amount_cents=(SELECT SUM(amount_cents) FROM refunds)",
                  "INSERT OR REPLACE INTO outbox VALUES ('x','T42','body')"]
        for sql in writes:
            with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError):
                session.execute(sql_call("write", "bad", sql))
        self.assertEqual(self.live.execute("SELECT COUNT(*) FROM cases").fetchone()[0], 1)


# 12. Command-line demo

def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--test", action="store_true", help="Run all embedded behavioral and scheduler tests")
    parser.add_argument("--plain", action="store_true", help="Run the baseline without AoD")
    parser.add_argument("--prior-refund", type=int, default=0, help="Prior refunds, in dollars")
    parser.add_argument("--concurrent-refund", type=int, default=400,
                        help="Refund committed after preparation, in dollars (default: 400)")
    parser.add_argument("--directory", help="New directory for an optional business.sqlite file")
    args = parser.parse_args()
    if args.test:
        loader = unittest.TestLoader()
        suite = unittest.TestSuite([loader.loadTestsFromTestCase(ConcreteRefundTests),
                                   loader.loadTestsFromTestCase(ExecutableDAGTests),
                                   loader.loadTestsFromTestCase(BufferedSQLTests)])
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    if min(args.prior_refund, args.concurrent_refund) < 0:
        parser.error("Refund amounts must be nonnegative")
    db = new_database(args.prior_refund * 100, args.directory)
    run = None
    try:
        concurrent = (lambda: external_refund(db, args.concurrent_refund * 100))
        hook = concurrent if args.concurrent_refund else None
        if args.plain:
            run = run_plain_refund_agent(db, after_prepare=hook)
            print("Plain application: candidate writes commit without replaying decisions.")
        else:
            run = run_refund_agent(db, after_prepare=hook)
            print(f"Prepared amount: ${run['prepared']['amount_cents'] / 100:.2f}")
            for attempt in run['attempts']:
                print(f"Attempt {attempt['attempt']} ({attempt['mode']}): {attempt['status']}")
                print("  " + ", ".join(f"{x['slot']}: {x['status']}" for x in attempt['llm']))
                print(f"  SQL reads executed: {len(attempt['new_sql_reads'])}")
        print(f"Committed amount: ${run['output']['amount_cents'] / 100:.2f}")
        print(f"Total refunds: ${total_refunded(db) / 100:.2f}")
        print("New model calls: " + ", ".join(x['stage'] for x in run['model'].calls))
        print("Notification: " + run['output']['notification'])
        return 0
    finally:
        if run is not None and 'store' in run:
            run['store'].close()
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
