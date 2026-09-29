#!/usr/bin/env python3
"""Dynamic AoD execution with an IN-MEMORY DAG, Memo, and selective repair.

Python 3.10+, SQLite 3.37+ (STRICT tables); standard library only.
No API key is needed: RefundModel is a scripted model substitute.

    python3 AoD_Refund_DAG_Demo.py
    python3 AoD_Refund_DAG_Demo.py --test
    python3 AoD_Refund_DAG_Demo.py --directory ./my_new_demo

DEFAULT: graph, memo, resume state, and demo business databases all live in RAM.
--directory optionally saves only the BUSINESS databases. The trace has no
SQLite tables, database connection, files, or automatic durable checkpoint.
Creating a new Store starts empty; keep the same Store throughout all retries.
This version provides no durable export/import facility.

Read in this order:
    WriteBuffer / BufferedSQL -> Store -> Runtime -> Engine -> agent_driver
    Then RefundModel, run_demo, and the correctness tests.

Store() owns native Python objects and dictionaries:
    nodes          node_id -> immutable Node, including typed parent references
    children       parent_id -> child IDs, for affected-descendant traversal
    attempts       attempt_id -> active node IDs, status, output root
    llm_memo       (workflow, code, logical slot, exact request) -> saved response
    pure_memo      (workflow, code, implementation, exact inputs) -> saved value
    resume_states  continuation + kept node IDs + local write-buffer state
Use store.nodes_for(attempt) to inspect an attempt; binding_status reports KEEP
when the same Node object has been retained from an earlier attempt. Values are
frozen Python mappings/tuples; Ref.value returns a mutable copy for the agent.
Canonical JSON is used for exact cache keys and business receipts, not a trace log.

The graph is discovered while agent_driver runs. Ref arguments create data edges,
control scopes create control edges, and consecutive SQL calls create conservative
order edges. Registered PURE functions must be deterministic. The runtime does
not infer dependencies inside arbitrary Python or an opaque model's reasoning.
There is no predefined refund DAG. SQL choices come from the model response.
This file is a standalone prototype, not an installed CRMArena/tau-bench adapter.

Every speculative SQL statement reads the CURRENT committed business database
with local changes overlaid by BufferedSQL. No database copy, image, retained
snapshot, CREATE VIEW, or transaction spans a model call. WriteBuffer keeps only
inserted rows, changed columns, deletions, and ordered write commands. A read-time
CTE applies these changes BEFORE SQL filtering, joins, and aggregation. Unchanged
columns/rows are fetched from the live database on each statement.

Final validation starts BEGIN IMMEDIATE and a NEW EMPTY buffer, replays the
driver with LLM calls disabled, then flushes only this replay's writes. Business
rows, outbox, and the workflow receipt commit together. A model-cache miss saves
the continuation and LOCAL buffer in RAM, then releases the transaction. Repair
resumes the missing LLM without rerunning its prefix; subsequent SQL uses current
committed data plus the retained buffer. The outbox is never delivered here.

Speculative observations may span different committed states, including during
repair; they are NOT a serializable read transaction. Only a successful final
replay's result/effects are authoritative. It reconstructs all decision inputs
under writer exclusion and never installs an old attempt's buffer. Saved history
is a record of past observations, not a promise about the database's present state.

A ResumeState does not truncate the SQL provenance needed for future validation.
The serial driver has one ready repair call. Affected old-node/effect lists in
plan_repair are diagnostic and memo candidates, not an arbitrary parallel-DAG
scheduler. Full history is retained: changed observations normally change later
model requests even if a model eventually selects the same business action.

Saved LLM responses define one sample per logical slot and exact request; lineage
alone cannot reproduce that sample. They stay in RAM until Store.release(workflow)
or Store.close(). Call release only after inspecting results and abandoning any
further use of that workflow's state. Resume buffers are freed after successful
repair/commit; graph and cache records remain inspectable until explicit release.
A process restart loses unfinished progress. Re-register the workflow and prepare
again; a durable business database's commit receipt still prevents duplicate writes.
Bump CODE_VERSION when changing driver/operator semantics.

Limits: one synchronous controller per Store, one ready repair node, eight final
attempts by default, and no guarantee of convergence under continuing conflicts.
The SQL adapter supports SELECT and single-table INSERT VALUES / UPDATE / DELETE
on fixed STRICT tables with one explicit TEXT/INTEGER primary key and binary
collations. Write expressions/predicates use the current row, literals, and
parameters; subqueries are supported in reads, not DML. Unsupported syntax is
rejected instead of bypassing the buffer. No
triggers, generated columns/keys, foreign keys, schema changes, RETURNING, upserts,
agent CTEs, schema-qualified table access, or arbitrary SQL adapter are provided.
Column values must match declared TEXT/INTEGER/REAL types (or allowed NULL).
SQL reads needing stable row order must include ORDER BY. The adapter is a small
demonstration backend; a general SQL engine integration needs its own equivalent
read-own-writes buffer, not this parser extended by guesswork.
No external effects, user simulator, hidden model memory, wall-clock inputs, or
random SQL are supported. Additional nondeterministic inputs need instrumentation.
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

# Bump when driver/operator semantics change. Also recorded in business receipts.
CODE_VERSION = "aod-live-buffer-dag@1"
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


@pure_function("request@1")
def build_request(history, config):
    # This complete object is exactly what the model adapter receives.
    return {"model": config["model"], "temperature": config["temperature"],
            "tools": config["tools"], "messages": history}


@pure_function("decode@1")
def decode_reply(reply):
    if reply.get("role") != "assistant":
        raise ValueError("Model must return an assistant message")
    calls = reply.get("calls", [])
    if not isinstance(calls, list):
        raise ValueError("calls must be a list")
    return {"finished": not calls, "calls": calls}


@pure_function("select_call@1")
def select_call(decision, index):
    return decision["calls"][index]


@pure_function("append_turn@1")
def append_turn(history, reply, observations):
    return history + [reply] + observations


# 2. In-memory lineage, result caches, and resume states ----------------------

@dataclass(frozen=True)
class Node:
    """One immutable operation and its typed upstream dependencies.

    args is the frozen argument recipe; output is a frozen Python value.
    attempt records creation. Later attempts can retain this same Node object.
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

    @property
    def parents(self):
        return set(self.data_parents + self.control_parents + self.order_parents)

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
class ResumeState:
    """An in-memory continuation and local effects from its executed prefix.

    This does not truncate validation lineage or survive process termination.
    No base-database contents are retained. Later reads use current committed data.
    """
    id: int
    workflow: str
    source_attempt: int
    frame: Any
    plan: Any
    buffer: BufferState | None = field(repr=False)
    status: str = "pending"
    result_attempt: int | None = None


class Store:
    """RAM-only execution state, shared by all attempts of a workflow.

    No SQLite connection, tables, trace files, or automatic durable checkpoint.
    Parent references describe lineage; children is an index for invalidation.
    Caches retain exact sampled LLM responses until explicit workflow release.
    One synchronous controller owns a Store; concurrent publication would need
    synchronization. Prepare all fallible values before publishing a node.
    """
    def __init__(self):
        self.workflows: dict[str, Any] = {}
        self.nodes: dict[int, Node] = {}
        self.children: dict[int, set[int]] = defaultdict(set)
        self.attempts: dict[int, Attempt] = {}
        self.llm_memo: dict[tuple, Any] = {}
        self.pure_memo: dict[tuple, Any] = {}
        self.resume_states: dict[int, ResumeState] = {}
        self._owner = object()
        self._next_node = self._next_attempt = self._next_resume = 1

    def register(self, spec):
        snapshot = freeze(spec)
        old = self.workflows.get(spec["id"])
        if old is not None and encode(old) != encode(snapshot):
            raise ValueError("Workflow ID already belongs to different inputs/code")
        self.workflows[spec["id"]] = snapshot

    def load(self, workflow):
        spec = thaw(self.workflows[workflow])
        if spec["code"] != CODE_VERSION or spec["driver"] != "agent_loop@1":
            raise ValueError("Unsupported workflow code/driver version")
        return spec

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
               controls=(), order=(), metadata=None, memo_entry=None, pure_entry=None):
        state = self.attempts[attempt]
        if state.status != "running":
            raise ValueError("Cannot append to a completed attempt")
        data_refs, control_refs, order_refs = references(args), list(controls), list(order)
        for ref in data_refs + control_refs + order_refs:
            if ref.owner is not self._owner or ref.node not in state.active_nodes:
                raise ValueError("Reference is outside this attempt's retained DAG")

        # Freeze first: application mutation cannot change history or memo values.
        frozen_output = freeze(output)
        node = Node(self._next_node, attempt, kind, impl, freeze(recipe(args)),
                    frozen_output, status, freeze(metadata or {}),
                    tuple(dict.fromkeys(r.node for r in data_refs)),
                    tuple(dict.fromkeys(r.node for r in control_refs)),
                    tuple(dict.fromkeys(r.node for r in order_refs)))
        memo_key = self.llm_key(*memo_entry) if memo_entry is not None else None
        pure_key = self.pure_key(*pure_entry) if pure_entry is not None else None
        for key, cache in ((memo_key, self.llm_memo), (pure_key, self.pure_memo)):
            if key is not None:
                if key[:2] != (state.workflow, self.workflows[state.workflow]["code"]):
                    raise ValueError("Memo entry belongs to different workflow/code")
                if key in cache:
                    raise ValueError("Invocation already cached; use its saved response")

        # Publish synchronously. This is ordinary process memory, with no durability.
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

    def plan_repair(self, failed_attempt, miss, candidate_attempt, frame):
        """Describe the affected old DAG and retain the current continuation's closure.

        Position matching covers only the common prefix before the missing LLM.
        Affected old tails are diagnostic/cache candidates; this serial driver
        resumes one ready call. It does not schedule arbitrary parallel branches.
        """
        current = self.nodes_for(failed_attempt)
        old = [] if candidate_attempt is None else self.nodes_for(candidate_attempt)
        by_position = {n.metadata["position"]: n for n in old}
        changed = []
        for node in current:
            previous = by_position.get(node.metadata["position"])
            if previous is not None and (
                    node.kind != previous.kind or node.impl != previous.impl
                    or node.status == "MISS" or encode(node.output) != encode(previous.output)):
                changed.append(previous.id)
        affected = [] if candidate_attempt is None else self.descendants(candidate_attempt, changed)
        affected_set = set(affected)
        effects = [n.id for n in old if n.kind == "SQL" and n.status == "WRITE"]
        roots = [frame["history"], frame["config"], frame["request"]] + frame["effect_nodes"]
        if frame["last_db"] is not None:
            roots.append(frame["last_db"])
        kept = sorted({n for root in roots for n in self.ancestors(root)})
        if miss.node in kept:
            raise ValueError("An unresolved LLM cannot be an input to its own frontier")
        return {
            "candidate_attempt": candidate_attempt,
            "frontier": [{"node": miss.node, "slot": miss.slot,
                          "request_node": miss.request_node}],
            "changed_prior_nodes": changed,
            "potentially_affected_nodes": affected,
            "retired_effect_candidates": [n for n in effects if n in affected_set],
            "unaffected_effect_candidates": [n for n in effects if n not in affected_set],
            "kept_nodes": kept,  # Observations already made by the failed check.
        }

    def capture_resume(self, workflow, source_attempt, frame, buffer, plan):
        source = self.attempts[source_attempt]
        if source.workflow != workflow or not set(plan["kept_nodes"]) <= source.active_nodes:
            raise ValueError("Resume state does not match the source attempt")
        identifier = self._next_resume
        state = ResumeState(identifier, workflow, source_attempt,
                            freeze(frame), freeze(plan), buffer)
        self.resume_states[identifier] = state
        self._next_resume += 1
        source.status = "needs_repair"
        return identifier

    def resume_state(self, identifier):
        return self.resume_states[identifier]

    def retain_resume(self, attempt, state):
        # Share the prefix's recorded values, not a preserved database state.
        if self.resume_states.get(state.id) is not state:
            raise ValueError("Unknown or superseded resume state")
        target = self.attempts[attempt]
        if target.workflow != state.workflow or target.status != "running":
            raise ValueError("Resume state belongs to a different workflow/attempt")
        kept = set(state.plan["kept_nodes"])
        if not kept <= self.nodes.keys():
            raise ValueError("Required lineage has been released")
        target.active_nodes.update(kept)  # Share original Node objects.

    def complete_repair(self, identifier, attempt, root):
        state = self.resume_states[identifier]
        if self.attempts[attempt].workflow != state.workflow:
            raise ValueError("Repair belongs to a different workflow")
        self.end(attempt, "prepared", root)
        self.resume_states[identifier] = replace(
            state, status="repaired", result_attempt=attempt, buffer=None)

    def release_buffers(self, workflow):
        """After commit, no saved speculative write buffer is needed."""
        for identifier, state in list(self.resume_states.items()):
            if state.workflow == workflow and state.buffer is not None:
                self.resume_states[identifier] = replace(state, buffer=None)

    def release(self, workflow):
        """Explicitly discard a completed/abandoned workflow's computation state.

        Call after inspecting results, when no engine will resume this workflow.
        Business rows and the authoritative commit receipt are unaffected.
        """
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
        for identifier, state in list(self.resume_states.items()):
            if state.workflow == workflow:
                del self.resume_states[identifier]
        self.workflows.pop(workflow, None)

    def close(self):
        """Discard all RAM state after the owning engines have stopped."""
        for mapping in (self.workflows, self.nodes, self.children, self.attempts,
                        self.llm_memo, self.pure_memo, self.resume_states):
            mapping.clear()
        # Never recycle IDs; stale Refs cannot alias new nodes in this Store.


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


# 4. The runtime appends DAG nodes; it is unaware of refund workflows ----------

class NeedsLLM(Exception):
    def __init__(self, slot, node, request_node):
        self.slot, self.node, self.request_node = slot, node, request_node
        super().__init__(f"No saved response matches {slot}")


class Runtime:
    def __init__(self, store, spec, db, model, *, cache_only, mode):
        self.store, self.spec, self.db, self.model = store, spec, db, model
        self.cache_only = cache_only
        self.attempt = store.begin(spec["id"], mode)
        self.controls: list[Ref] = []
        self.last_db: Ref | None = None
        self.used_slots = set()
        self.writes = []
        self.effect_nodes = []
        self.position = 0
        self.frame = None
        self.buffer = WriteBuffer()  # Every attempt starts empty, including final replay.
        self._sql_session = None

    def _record(self, kind, impl, args, output, status="COMPUTE", **kw):
        metadata = {**kw.pop("metadata", {}), "position": self.position}
        self.position += 1
        return self.store.record(self.attempt, kind, impl, args, output, status,
                                 controls=self.controls, metadata=metadata, **kw)

    def input(self, value):
        return self._record("INPUT", "literal@1", value, value)

    def pure(self, impl, *args):
        inputs = freeze(resolve(args))
        cached = self.store.lookup_pure(self.spec, impl, inputs)
        if cached is not CACHE_MISS:
            return self._record("PURE", impl, args, thaw(cached), "REUSE")
        output = PURE[impl](*thaw(inputs))
        return self._record("PURE", impl, args, output,
                            pure_entry=(self.spec, impl, inputs))

    def continuation(self, turn, history, config, request):
        """Save state just BEFORE this logical LLM invocation is attempted."""
        return {"turn": turn, "history": history.node, "config": config.node,
                "request": request.node, "position": self.position,
                "used_slots": sorted(self.used_slots),
                "last_db": None if self.last_db is None else self.last_db.node,
                "writes": self.writes.copy(), "effect_nodes": self.effect_nodes.copy()}

    def resume(self, state: ResumeState):
        if state.buffer is None:
            raise ValueError("The resume state's write buffer has been released")
        self.buffer = WriteBuffer.restore(state.buffer)
        self._sql_session = None
        self.store.retain_resume(self.attempt, state)
        frame = thaw(state.frame)
        self.position, self.used_slots = frame["position"], set(frame["used_slots"])
        self.last_db = None if frame["last_db"] is None else self.store.ref(frame["last_db"])
        self.writes, self.effect_nodes = frame["writes"], frame["effect_nodes"]
        return frame

    @contextmanager
    def control(self, condition):
        self.controls.append(condition)
        try:
            yield
        finally:
            self.controls.pop()

    def llm(self, slot, request):
        """Replay one logical call, not an unrelated new sample of the prompt."""
        address = encode(slot)
        if address in self.used_slots:
            raise ValueError("Two intended calls need distinct logical slots")
        self.used_slots.add(address)
        current_request = request.data
        cached = self.store.lookup(self.spec, slot, current_request)
        if cached is CACHE_MISS:
            if self.cache_only:
                missing = self._record("LLM", "model@1", [request], None, "MISS",
                                       metadata={"slot": slot})
                raise NeedsLLM(slot, missing.node, request.node)
            output = self.model(request.value)
            return self._record("LLM", "model@1", [request], output, "CALL",
                                metadata={"slot": slot},
                                memo_entry=(self.spec, slot, current_request))
        return self._record("LLM", "model@1", [request],
                            thaw(cached), "REUSE",
                            metadata={"slot": slot})

    def sql(self, call_ref):
        """Read current committed rows + own buffer, or stage a local write."""
        call = call_ref.value
        mode, sql, params = call["mode"], call["sql"], call["params"]
        data = self.sql_session().execute(call)
        observation = {"role": "tool", "name": call.get("label", "sql"),
                       "result": data}
        result = self._record("SQL", "execute_sql@1", [call_ref], observation,
                              "READ" if mode == "read" else "WRITE",
                              order=[] if self.last_db is None else [self.last_db],
                              metadata={"sql": sql, "params": params})
        self.last_db = result
        if mode == "write":
            self.writes.append(call)
            self.effect_nodes.append(result.node)
        return result

    def sql_session(self):
        if self._sql_session is None:
            self._sql_session = BufferedSQL(self.db, self.spec["tables"], self.buffer)
        return self._sql_session

    def flush(self):
        if not self.cache_only:
            raise RuntimeError("Only final validation may publish buffered writes")
        self.sql_session().flush()

    def output(self, result):
        return self._record("OUTPUT", "return@1", [result], result.value)


# 5. The replayable control program. No domain-specific graph or decisions. ----

def agent_driver(rt: Runtime, frame=None) -> Ref:
    if frame is None:
        history = rt.input(rt.spec["initial_messages"])
        config = rt.input(rt.spec["config"])
        start = 0
    else:
        # Reuse the captured graph bindings; no prefix queries or builders run.
        history, config = rt.store.ref(frame["history"]), rt.store.ref(frame["config"])
        start = frame["turn"]
    for turn in range(start, rt.spec["max_turns"]):
        request = (rt.store.ref(frame["request"]) if frame is not None and turn == start
                   else rt.pure("request@1", history, config))
        rt.frame = rt.continuation(turn, history, config, request)
        reply = rt.llm(("agent_loop@1", turn), request)
        decision = rt.pure("decode@1", reply)
        with rt.control(decision):
            if decision.value["finished"]:
                return rt.output(reply)
            observations = []
            for index in range(len(decision.value["calls"])):
                call = rt.pure("select_call@1", decision, index)
                observations.append(rt.sql(call))
            history = rt.pure("append_turn@1", history, reply, observations)
    raise RuntimeError("Maximum agent turns reached; no commit is allowed")


# 6. Speculation and final atomic replay --------------------------------------

@dataclass
class Result:
    attempt: int | None
    status: str
    output: Any = None
    writes: Any = None
    missing_slot: Any = None
    resume_state: int | None = None
    repair_plan: Any = None


class Engine:
    """Coordinate live speculation, continuation repair, and atomic final replay.

    Store owns DAG/memo/resume state. Each short-lived Runtime owns its own
    WriteBuffer. Engine never owns a database snapshot or a prepared write set
    that can be installed without replaying. The business receipt is authoritative.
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
        """Live per-statement reads and a new local buffer; model calls allowed."""
        spec = self.store.load(workflow)
        if self.live.in_transaction:
            raise RuntimeError("Preparation requires an idle live connection")
        committed = self._committed_result(spec)
        if committed is not None:
            return committed
        rt = Runtime(self.store, spec, self.live, self.model,
                     cache_only=False, mode="live_buffered")
        try:
            root = agent_driver(rt)
            self.store.end(rt.attempt, "prepared", root.node)
            return Result(rt.attempt, "prepared", root.value, rt.writes)
        except BaseException:
            self.store.end(rt.attempt, "failed")
            raise

    def try_commit(self, workflow):
        """Replay under writer exclusion with an EMPTY buffer, then flush atomically."""
        spec = self.store.load(workflow)
        if self.live.in_transaction:
            raise RuntimeError("Commit requires an idle live connection")
        candidate = self.store.latest_candidate(workflow)
        rt = None
        self.live.execute("BEGIN IMMEDIATE")
        try:
            committed = self._committed_result(spec)
            if committed is not None:
                self.live.rollback()
                return committed
            rt = Runtime(self.store, spec, self.live, self.model,
                         cache_only=True, mode="final_transaction")
            root = agent_driver(rt)
            rt.flush()  # Only writes freshly reconstructed under this transaction.
            self.validator(self.live, spec, root.value)
            self.live.execute("INSERT INTO workflow_commits VALUES (?,?,?)",
                              (workflow, encode(spec), encode(root.value)))
            self.live.commit()  # business rows + outbox + receipt are atomic
        except NeedsLLM as miss:
            try:
                local_buffer = rt.buffer.save()  # No base rows or DB image copied.
            finally:
                self.live.rollback()  # release live locks BEFORE model execution
            plan = self.store.plan_repair(rt.attempt, miss, candidate, rt.frame)
            resume_id = self.store.capture_resume(workflow, rt.attempt, rt.frame, local_buffer, plan)
            return Result(rt.attempt, "needs_repair", missing_slot=miss.slot,
                          resume_state=resume_id, repair_plan=plan)
        except BaseException:
            self.live.rollback()
            if rt is not None:
                self.store.end(rt.attempt, "failed")
            raise
        # The receipt above is authoritative if a crash happens before this hint.
        self.store.end(rt.attempt, "committed", root.node)
        self.store.release_buffers(workflow)
        return Result(rt.attempt, "committed", root.value, rt.writes)

    def repair(self, resume_id):
        """Resume the captured continuation in RAM, outside the live transaction."""
        if self.live.in_transaction:
            raise RuntimeError("Repair must run outside the live transaction")
        state = self.store.resume_state(resume_id)
        spec = self.store.load(state.workflow)
        plan = thaw(state.plan)
        frontier = plan["frontier"]
        if len(frontier) != 1 or frontier[0]["request_node"] != state.frame["request"]:
            raise ValueError("This serial driver requires one matching ready repair node")
        committed = self._committed_result(spec)
        if committed is not None:
            return committed
        if state.status == "repaired":
            attempt = state.result_attempt
            root = self.store.attempts[attempt].root
            return Result(attempt, "repaired", self.store.ref(root).value,
                          self.store.effect_payloads(attempt),
                          resume_state=resume_id, repair_plan=plan)
        if state.buffer is None:
            raise ValueError("The resume state's write buffer has been released")
        rt = None
        try:
            rt = Runtime(self.store, spec, self.live, self.model,
                         cache_only=False, mode="repair_frontier")
            frame = rt.resume(state)
            root = agent_driver(rt, frame=frame)
            self.store.complete_repair(resume_id, rt.attempt, root.node)
            return Result(rt.attempt, "repaired", root.value, rt.writes,
                          resume_state=resume_id, repair_plan=plan)
        except BaseException:
            if rt is not None:
                self.store.end(rt.attempt, "failed")
            raise

    def finish(self, workflow, max_attempts=8):
        for attempt in range(max_attempts):
            result = self.try_commit(workflow)
            if result.status != "needs_repair":
                return result
            if attempt + 1 < max_attempts:
                self.repair(result.resume_state)  # resumes the captured continuation
        raise RuntimeError("Continued conflicts prevented commit; retry later")


# 7. Demo fixture and an EXPLICITLY SIMULATED model ----------------------------

SCHEMA = """
CREATE TABLE cases(id TEXT PRIMARY KEY, customer_id TEXT, complaint TEXT,
                   delay_days INTEGER, status TEXT, note TEXT) STRICT;
CREATE TABLE customers(id TEXT PRIMARY KEY, cap_cents INTEGER) STRICT;
CREATE TABLE refunds(id TEXT PRIMARY KEY, case_id TEXT, customer_id TEXT,
                     amount_cents INTEGER CHECK(amount_cents>=0)) STRICT;
CREATE TABLE policy_notes(customer_id TEXT PRIMARY KEY, note TEXT) STRICT;
CREATE TABLE outbox(id TEXT PRIMARY KEY, case_id TEXT, body TEXT) STRICT;
CREATE TABLE workflow_commits(id TEXT PRIMARY KEY, spec TEXT, output TEXT) STRICT;
INSERT INTO cases VALUES ('T42','C7','Package arrived late',9,'open','');
INSERT INTO customers VALUES ('C7',50000);
INSERT INTO policy_notes VALUES ('C7','Escalate exhausted allowance to a human');
"""


def connect_business(path, initialize=False):
    db = sqlite3.connect(str(path), isolation_level=None, cached_statements=0)
    db.row_factory = sqlite3.Row
    if initialize:
        db.executescript(SCHEMA)
    return db


def make_spec(workflow="refund-T42"):
    return {
        "id": workflow, "code": CODE_VERSION, "driver": "agent_loop@1",
        "max_turns": 12,
        "tables": ["cases", "customers", "refunds", "policy_notes", "outbox"],
        "initial_messages": [
            {"role": "system", "content":
             "Resolve the complaint using SQL. Recommend up to $400 for a delay "
             "of at least 7 days. Respect the cumulative refund cap. If the cap "
             "is exhausted, read policy_notes and escalate. Write a notification "
             "to outbox. Use stable identifiers from workflow_id. "
             "Return assistant messages with content and a calls list; each SQL "
             "call contains mode, sql, params, and a label. Empty calls means done. "
             "Amounts are integer cents. "
             "Schema: cases(id,customer_id,complaint,delay_days,status,note); "
             "customers(id,cap_cents); refunds(id,case_id,customer_id,amount_cents); "
             "policy_notes(customer_id,note); outbox(id,case_id,body)."},
            {"role": "user", "content": {"case_id": "T42", "workflow_id": workflow}},
        ],
        "config": {"model": "scripted-refund-model@1", "temperature": 0,
                   "tools": [{"name": "sql", "fields": ["mode", "sql", "params", "label"]}]},
    }


def sql_call(mode, label, sql, *params):
    return {"mode": mode, "label": label, "sql": sql, "params": list(params)}


def model_reply(content, *calls):
    return {"role": "assistant", "content": content, "calls": list(calls)}


class RefundModel:
    """Input-driven scripted responses. This is NOT the runtime or a real LLM.

    Produces the next SQL call from actual observations, including a previously
    unseen policy-query branch when allowance becomes exhausted.
    """
    def __init__(self, live):
        self.live = live
        self.calls = []

    def __call__(self, request):
        if self.live.in_transaction:
            raise AssertionError("A model call occurred inside the live transaction")
        self.calls.append(encode(request))
        history = request["messages"]
        task = next(m["content"] for m in history if m["role"] == "user")
        case, workflow = task["case_id"], task["workflow_id"]
        seen = {m["name"]: m["result"] for m in history if m["role"] == "tool"}
        if "ticket" not in seen:
            return model_reply("Read the complaint.", sql_call("read", "ticket",
                "SELECT id,customer_id,complaint,delay_days FROM cases WHERE id=?", case))
        ticket = seen["ticket"]["rows"][0]
        customer = ticket["customer_id"]
        if "allowance" not in seen:
            recommendation = 40000 if ticket["delay_days"] >= 7 else 0
            return model_reply({"analysis": "Complaint analyzed; check allowance next.",
                                "recommended_cents": recommendation},
                sql_call("read", "allowance",
                "SELECT cap_cents,(SELECT COALESCE(SUM(amount_cents),0) "
                "FROM refunds WHERE customer_id=?) AS used_cents "
                "FROM customers WHERE id=?", customer, customer))
        allowance = seen["allowance"]["rows"][0]
        remaining = max(0, allowance["cap_cents"] - allowance["used_cents"])
        # Consume the saved analysis in the history, just as a later LLM would.
        recommendation = next(m["content"]["recommended_cents"] for m in history
                              if m["role"] == "assistant"
                              and isinstance(m["content"], dict)
                              and "recommended_cents" in m["content"])
        amount = min(recommendation, remaining)
        if remaining == 0 and "policy" not in seen:
            return model_reply("The allowance is exhausted; check escalation policy.",
                sql_call("read", "policy",
                         "SELECT note FROM policy_notes WHERE customer_id=?", customer))
        if "notice" in seen:
            return model_reply({"outcome": "refund" if amount else "escalated",
                                "amount_cents": amount})
        if amount:
            body = f"Your refund is ${amount / 100:.2f}."
            return model_reply(f"Refund ${amount / 100:.2f} and prepare a notice.",
                sql_call("write", "refund",
                    "INSERT INTO refunds VALUES (?,?,?,?)", workflow + "/refund",
                    case, customer, amount),
                sql_call("write", "case_update",
                    "UPDATE cases SET status=?,note=? WHERE id=?", "resolved", body, case),
                sql_call("write", "notice",
                    "INSERT INTO outbox VALUES (?,?,?)", workflow + "/notice", case, body))
        body = seen.get("policy", {"rows": [{"note": "Escalate for review"}]})["rows"][0]["note"]
        return model_reply("Escalate this case without issuing a refund.",
            sql_call("write", "case_update",
                "UPDATE cases SET status=?,note=? WHERE id=?", "escalated", body, case),
            sql_call("write", "notice",
                "INSERT INTO outbox VALUES (?,?,?)", workflow + "/notice", case, body))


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


def fixture(directory=None):
    path = ":memory:"
    if directory is not None:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "business.sqlite"
        if path.exists():
            raise ValueError("Use a new directory; existing demo data will not be overwritten")
    live = connect_business(path, initialize=True)
    store = Store()  # No path; reused throughout the workflow's retries.
    model = RefundModel(live)
    engine = Engine(store, live, model, check_refund_cap)
    spec = make_spec()
    store.register(spec)
    return store, live, model, engine, spec["id"]


# 8. Executable walkthrough ---------------------------------------------------

def show(store, label, result):
    print(f"\n{label}: {result.status}")
    if result.repair_plan:
        plan = result.repair_plan
        print("  Frontier:", [n["slot"] for n in plan["frontier"]])
        print("  Retained DAG nodes:", len(plan["kept_nodes"]))
    if result.attempt is not None:
        for node in store.nodes_for(result.attempt):
            status = store.binding_status(result.attempt, node)
            if node.kind == "LLM":
                print(f"  L{node.metadata['slot'][1]}: {status}")
            elif node.kind == "SQL":
                observation = node.value
                print(f"  SQL {observation['name']}: {status} {observation['result']}")
    if result.output:
        print("  Result:", result.output["content"])


def run_demo(directory=None):
    print("Store: native Python graph, Memo, and ResumeState objects in RAM.")
    print("Business DB:", "RAM" if directory is None else str(directory))
    print("SQL: current committed rows + local write buffer; no database images.")
    print("WRITE means staged; only a completed final replay flushes to the database.")
    store, live, model, engine, workflow = fixture(directory)
    try:
        first = engine.prepare(workflow)
        show(store, "Initial speculative execution", first)
        assert total_refunded(live) == 0
        external_refund(live, 40000)
        failed = engine.try_commit(workflow)
        show(store, "Final check after concurrent $400 refund", failed)

        # A new Engine reuses the SAME Store; this is not a process restart.
        model = RefundModel(live)
        engine = Engine(store, live, model, check_refund_cap)
        repaired = engine.repair(failed.resume_state)
        show(store, "Resume at L2 using retained RAM state", repaired)
        show(store, "Final atomic replay", engine.try_commit(workflow))
        show(store, "Idempotent commit retry", engine.try_commit(workflow))
        assert total_refunded(live) == 50000
        print("\nCommitted cumulative refunds: $500.00")
        print("New model calls during repair:", len(model.calls), "(L2 and L3)")
        print("RAM trace:", len(store.nodes), "nodes;", len(store.llm_memo), "LLM entries")
        store.release(workflow)  # Once results have been inspected.
        assert not store.nodes and not store.llm_memo and not store.resume_states
    finally:
        store.close()
        live.close()

    branch_directory = None if directory is None else Path(directory) / "branch_change"
    store, live, model, engine, workflow = fixture(branch_directory)
    try:
        engine.prepare(workflow)
        external_refund(live, 50000)
        failed = engine.try_commit(workflow)
        changed = engine.repair(failed.resume_state)
        show(store, "New branch after allowance becomes exhausted", changed)
        show(store, "Commit escalation branch", engine.try_commit(workflow))
        assert live.execute("SELECT COUNT(*) FROM refunds WHERE case_id='T42'").fetchone()[0] == 0
        print("\nThe new DAG contains a policy query; the old refund was discarded.")
    finally:
        store.close()
        live.close()

    # A commit can become visible halfway through the FIRST execution too.
    # The callback represents another committed business transaction between SQL
    # statements; the tests also exercise this using a separate DB connection.
    interleaved_directory = None if directory is None else Path(directory) / "live_reads"
    store, live, model, engine, workflow = fixture(interleaved_directory)
    injected = False

    def interleaved_model(request):
        nonlocal injected
        response = model(request)
        if not injected and any(m.get("name") == "ticket" for m in request["messages"]):
            external_refund(live, 40000)
            injected = True
        return response

    try:
        engine = Engine(store, live, interleaved_model, check_refund_cap)
        current = engine.prepare(workflow)
        show(store, "A $400 commit between ticket and allowance SQL during preparation", current)
        assert current.output["content"]["amount_cents"] == 10000
        assert total_refunded(live) == 40000
        show(store, "Commit using a fresh empty buffer", engine.try_commit(workflow))
        assert total_refunded(live) == 50000
        assert len(model.calls) == 4
    finally:
        store.close()
        live.close()
    print("\nExecution state released; no trace/checkpoint files were written.")
    if directory is not None:
        print("Only the business databases remain in:", directory)


# 9. Correctness checks for concrete recovery/commit risks ---------------------

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store, self.live, self.model, self.engine, self.workflow = fixture(self.tmp.name)

    def tearDown(self):
        self.store.close()
        self.live.close()
        self.tmp.cleanup()

    def drop_llm_slot(self, workflow, turn):
        """Fault injection only: normal cache entries live until workflow release."""
        for key in list(self.store.llm_memo):
            if key[0] == workflow and key[2] == encode(["agent_loop@1", turn]):
                del self.store.llm_memo[key]

    def test_selective_repair_and_atomic_commit(self):
        self.engine.prepare(self.workflow)
        self.assertEqual(len(self.model.calls), 4)
        self.assertEqual(total_refunded(self.live), 0)
        external_refund(self.live, 40000)
        check = self.engine.try_commit(self.workflow)
        self.assertEqual(check.status, "needs_repair")
        self.assertEqual(len(self.model.calls), 4)
        retained = {n: self.store.nodes[n] for n in check.repair_plan["kept_nodes"]}
        # Fail the test if the old recovery entry point is used.
        with patch.object(self.engine, "prepare", side_effect=AssertionError("Restarted from entry")):
            repair = self.engine.repair(check.resume_state)
        self.assertEqual(self.store.llm_statuses(repair.attempt), ["KEEP", "KEEP", "CALL", "CALL"])
        executed = self.store.new_nodes(repair.attempt)
        sql_names = [n.value["name"] for n in executed if n.kind == "SQL"]
        self.assertEqual(sql_names, ["refund", "case_update", "notice"])
        self.assertFalse(any(n.kind == "INPUT" for n in executed))
        # Only L3's request is built; L2 uses the captured request directly.
        self.assertEqual(sum(n.impl == "request@1" for n in executed), 1)
        active = {n.id for n in self.store.nodes_for(repair.attempt)}
        self.assertTrue(set(check.repair_plan["kept_nodes"]).issubset(active))
        for n, original in retained.items():
            self.assertIs(self.store.nodes[n], original)
        self.assertIsNone(self.store.resume_state(check.resume_state).buffer)
        result = self.engine.try_commit(self.workflow)
        self.assertEqual(result.output["content"]["amount_cents"], 10000)
        self.assertEqual(total_refunded(self.live), 50000)
        self.assertEqual(self.engine.try_commit(self.workflow).status, "already_committed")
        self.assertEqual(self.engine.prepare(self.workflow).status, "already_committed")
        self.assertEqual(len(self.model.calls), 6)
        self.assertEqual(self.live.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 1)

    def test_new_branch_discards_old_writes(self):
        self.engine.prepare(self.workflow)
        external_refund(self.live, 50000)
        failed = self.engine.try_commit(self.workflow)
        result = self.engine.repair(failed.resume_state)
        names = [n.value["name"] for n in self.store.nodes_for(result.attempt)
                 if n.kind == "SQL"]
        self.assertIn("policy", names)
        self.assertNotIn("refund", names)
        self.assertEqual(self.store.llm_statuses(result.attempt), ["KEEP", "KEEP", "CALL", "CALL", "CALL"])
        self.assertEqual(len(failed.repair_plan["retired_effect_candidates"]), 3)
        self.engine.finish(self.workflow)
        self.assertEqual(self.live.execute("SELECT status FROM cases").fetchone()[0], "escalated")
        self.assertEqual(total_refunded(self.live), 50000)

    def test_full_history_change_reruns_later_calls_even_if_amount_is_same(self):
        self.engine.prepare(self.workflow)
        external_refund(self.live, 5000)
        failed = self.engine.try_commit(self.workflow)
        repair = self.engine.repair(failed.resume_state)
        self.assertEqual(repair.output["content"]["amount_cents"], 40000)
        self.assertEqual(self.store.llm_statuses(repair.attempt), ["KEEP", "KEEP", "CALL", "CALL"])

    def test_same_llm_output_does_not_hide_changed_earlier_history(self):
        self.engine.prepare(self.workflow)
        self.live.execute("UPDATE cases SET delay_days=10 WHERE id='T42'")
        failed = self.engine.try_commit(self.workflow)
        repair = self.engine.repair(failed.resume_state)
        # L1 returns the same action, but all later histories still contain 10, not 9.
        self.assertEqual(self.store.llm_statuses(repair.attempt), ["KEEP", "CALL", "CALL", "CALL"])

    def test_irrelevant_column_and_new_engine_reuse_the_same_store(self):
        self.engine.prepare(self.workflow)
        self.live.execute("UPDATE cases SET note='unread field'")
        # The same Store owns all retained results across Engine instances.
        self.model = RefundModel(self.live)
        self.engine = Engine(self.store, self.live, self.model, check_refund_cap)
        result = self.engine.prepare(self.workflow)
        self.assertEqual(self.store.llm_statuses(result.attempt), ["REUSE"] * 4)
        self.assertEqual(self.model.calls, [])
        self.engine.finish(self.workflow)

    def test_cache_miss_after_staging_preserves_buffer_and_publishes_nothing(self):
        self.engine.prepare(self.workflow)
        # Inject a cache miss after the writes; normal execution pins active samples.
        self.drop_llm_slot(self.workflow, 3)
        result = self.engine.try_commit(self.workflow)
        self.assertEqual(result.status, "needs_repair")
        self.assertEqual(total_refunded(self.live), 0)
        self.assertEqual(self.live.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 0)
        self.assertEqual(self.live.execute("SELECT status FROM cases").fetchone()[0], "open")
        self.assertEqual(self.live.execute("SELECT COUNT(*) FROM workflow_commits").fetchone()[0], 0)
        self.assertEqual(len(self.model.calls), 4)
        state = self.store.resume_state(result.resume_state)
        buffer = WriteBuffer.restore(state.buffer)
        session = BufferedSQL(self.live, self.store.load(self.workflow)["tables"], buffer)
        self.assertEqual(session.read("SELECT SUM(amount_cents) AS total FROM refunds"),
                         [{"total": 40000}])
        self.assertEqual(session.read("SELECT COUNT(*) AS n FROM outbox"), [{"n": 1}])
        self.assertEqual(len(state.buffer.commands), 3)
        # Only own insert rows / changed columns exist in the saved write buffer.
        self.assertEqual(thaw(state.buffer.updated[0][2]),
                         {"status": "resolved", "note": "Your refund is $400.00."})
        # Prefix effects survive as local changes; recovery does not execute them again.
        with patch.object(Runtime, "sql", side_effect=AssertionError("Reexecuted prefix SQL")):
            repaired = self.engine.repair(result.resume_state)
        self.assertEqual(len(repaired.writes), 3)
        self.assertEqual(len(result.repair_plan["unaffected_effect_candidates"]), 3)
        self.assertEqual(result.repair_plan["retired_effect_candidates"], [])
        kept_effects = set(state.frame["effect_nodes"])
        self.assertTrue(kept_effects.issubset({n.id for n in self.store.nodes_for(repaired.attempt)}))
        self.assertFalse(any(n.impl == "request@1" for n in self.store.new_nodes(repaired.attempt)))
        self.assertEqual(self.engine.repair(result.resume_state).attempt, repaired.attempt)
        self.engine.finish(self.workflow)
        self.assertEqual(len(self.model.calls), 5)

    def test_resume_state_survives_connection_and_engine_recreation_with_same_store(self):
        self.engine.prepare(self.workflow)
        external_refund(self.live, 40000)
        failed = self.engine.try_commit(self.workflow)
        # Reopen only the business connection; the Store remains in RAM.
        self.live.close()
        self.live = connect_business(Path(self.tmp.name) / "business.sqlite")
        self.model = RefundModel(self.live)
        self.engine = Engine(self.store, self.live, self.model, check_refund_cap)
        repaired = self.engine.repair(failed.resume_state)
        self.assertEqual(repaired.output["content"]["amount_cents"], 10000)
        self.assertEqual(len(self.model.calls), 2)
        self.engine.finish(self.workflow)
        self.assertEqual(total_refunded(self.live), 50000)

    def test_updates_after_capture_are_detected_by_next_final_transaction(self):
        self.engine.prepare(self.workflow)
        external_refund(self.live, 40000)
        first = self.engine.try_commit(self.workflow)
        external_refund(self.live, 5000, "another-external")
        repair = self.engine.repair(first.resume_state)
        # The saved L2 request still contains the earlier observation. Repair is
        # speculative; final replay must certify it again against current data.
        self.assertEqual(repair.output["content"]["amount_cents"], 10000)
        second = self.engine.try_commit(self.workflow)
        self.assertEqual(second.status, "needs_repair")
        self.assertEqual(total_refunded(self.live), 45000)
        repair = self.engine.repair(second.resume_state)
        self.assertEqual(repair.output["content"]["amount_cents"], 5000)
        self.engine.finish(self.workflow)
        self.assertEqual(total_refunded(self.live), 50000)

    def test_new_reads_after_resume_see_latest_commits_and_retained_prefix_writes(self):
        class ReadAfterWriteModel(RefundModel):
            def __call__(self, request):
                response = super().__call__(request)
                history = request["messages"]
                verified = any(m.get("name") == "verify_refund" for m in history)
                if response["calls"] or verified:
                    return response
                task = next(m["content"] for m in history if m["role"] == "user")
                return model_reply("Read back the staged refund.", sql_call(
                    "read", "verify_refund", "SELECT amount_cents, "
                    "(SELECT SUM(amount_cents) FROM refunds) AS total_cents "
                    "FROM refunds WHERE id=?",
                    task["workflow_id"] + "/refund"))

        spec = make_spec("post-write-read")
        spec["config"]["model"] = "read-after-write-model@1"
        self.store.register(spec)
        model = ReadAfterWriteModel(self.live)
        engine = Engine(self.store, self.live, model, check_refund_cap)
        engine.prepare(spec["id"])
        self.drop_llm_slot(spec["id"], 3)
        failed = engine.try_commit(spec["id"])
        self.assertEqual(total_refunded(self.live), 0)
        external_refund(self.live, 5000, "committed-after-resume-capture")
        repaired = engine.repair(failed.resume_state)
        sql = [n for n in self.store.new_nodes(repaired.attempt) if n.kind == "SQL"]
        self.assertEqual(len(sql), 1)
        self.assertEqual(sql[0].value["result"]["rows"],
                         [{"amount_cents": 40000, "total_cents": 45000}])
        engine.finish(spec["id"])
        self.assertEqual(total_refunded(self.live), 45000)

    def test_two_speculative_workflows_cannot_exceed_cap(self):
        self.live.execute("INSERT INTO cases VALUES (?,?,?,?,?,?)",
                          ("T43", "C7", "Another delayed package", 9, "open", ""))
        second = make_spec("second-agent")
        second["initial_messages"][1]["content"]["case_id"] = "T43"
        self.store.register(second)
        self.engine.prepare(self.workflow)
        self.engine.prepare(second["id"])
        self.engine.finish(self.workflow)
        self.assertEqual(self.engine.try_commit(second["id"]).status, "needs_repair")
        self.engine.finish(second["id"])
        self.assertEqual(total_refunded(self.live), 50000)

    def test_read_own_writes_and_recorded_closure(self):
        rt = Runtime(self.store, self.store.load(self.workflow), self.live, self.model,
                     cache_only=False, mode="test")
        decision = rt.input({"branch": "write_then_read"})
        with rt.control(decision):
            write = rt.sql(rt.input(sql_call("write", "write",
                "UPDATE cases SET status=? WHERE id=?", "pending", "T42")))
            read = rt.sql(rt.input(sql_call("read", "read",
                "SELECT status FROM cases WHERE id=?", "T42")))
        self.assertEqual(read.value["result"]["rows"][0]["status"], "pending")
        self.assertEqual(self.live.execute("SELECT status FROM cases").fetchone()[0], "open")
        closure = self.store.ancestors(read.node)
        self.assertIn(write.node, closure)
        self.assertIn(decision.node, closure)
        node = self.store.nodes[read.node]
        self.assertIn(write.node, node.order_parents)
        self.assertIn(decision.node, node.control_parents)
        self.assertIn(read.node, self.store.children[write.node])

    def test_distinct_samples_and_changed_config_do_not_alias(self):
        spec = self.store.load(self.workflow)
        rt = Runtime(self.store, spec, self.live, self.model, cache_only=False, mode="test")
        request = rt.input(build_request(spec["initial_messages"], spec["config"]))
        rt.llm(("sample", 0), request)
        rt.llm(("sample", 1), request)
        with self.assertRaises(ValueError):
            rt.llm(("sample", 1), request)
        rt2 = Runtime(self.store, spec, self.live, self.model, cache_only=False, mode="test")
        changed = request.value
        changed["temperature"] = 1
        rt2.llm(("sample", 0), rt2.input(changed))
        self.assertEqual(len(self.model.calls), 3)

    def test_store_recording_and_graph_queries_need_no_sqlite_or_file_io(self):
        spec = make_spec("ram-only")
        with patch.object(sqlite3, "connect", side_effect=AssertionError("Trace used SQLite")), \
             patch("builtins.open", side_effect=AssertionError("Trace opened a file")):
            store = Store()
            store.register(spec)
            rt = Runtime(store, spec, None, lambda request: model_reply("done"),
                         cache_only=False, mode="test")
            history = rt.input(spec["initial_messages"])
            config = rt.input(spec["config"])
            request = rt.pure("request@1", history, config)
            reply = rt.llm(("agent_loop@1", 0), request)
            self.assertIn(request.node, store.ancestors(reply.node))
            self.assertIn(reply.node, store.descendants(rt.attempt, [history.node]))
            self.assertIsNot(store.lookup(spec, ("agent_loop@1", 0), request.value), CACHE_MISS)
            store.close()

    def test_new_store_loses_unfinished_progress_and_restarts_preparation(self):
        spec = self.store.load(self.workflow)
        self.engine.prepare(self.workflow)
        external_refund(self.live, 40000)
        failed = self.engine.try_commit(self.workflow)
        self.store.close()
        self.store = Store()
        self.assertEqual(self.store.nodes, {})
        self.assertEqual(self.store.llm_memo, {})
        self.store.register(spec)
        self.model = RefundModel(self.live)
        self.engine = Engine(self.store, self.live, self.model, check_refund_cap)
        with self.assertRaises(KeyError):
            self.engine.repair(failed.resume_state)
        prepared = self.engine.prepare(self.workflow)
        self.assertEqual(self.store.llm_statuses(prepared.attempt), ["CALL"] * 4)
        self.assertEqual(prepared.output["content"]["amount_cents"], 10000)
        self.engine.finish(self.workflow)
        self.assertEqual(total_refunded(self.live), 50000)

    def test_business_receipt_prevents_duplicates_after_all_ram_state_is_lost(self):
        spec = self.store.load(self.workflow)
        self.engine.prepare(self.workflow)
        self.engine.finish(self.workflow)
        self.store.close()
        self.live.close()
        self.store = Store()
        self.store.register(spec)
        self.live = connect_business(Path(self.tmp.name) / "business.sqlite")
        self.model = RefundModel(self.live)
        self.engine = Engine(self.store, self.live, self.model, check_refund_cap)
        self.assertEqual(self.engine.prepare(self.workflow).status, "already_committed")
        self.assertEqual(self.engine.try_commit(self.workflow).status, "already_committed")
        self.assertEqual(total_refunded(self.live), 40000)
        self.assertEqual(self.live.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 1)
        self.assertEqual(self.model.calls, [])

    def test_mutating_application_values_cannot_change_nodes_or_memo(self):
        spec = self.store.load(self.workflow)
        shared_reply = model_reply({"items": [1]})
        rt = Runtime(self.store, spec, self.live, lambda request: shared_reply,
                     cache_only=False, mode="test")
        original = build_request(spec["initial_messages"], spec["config"])
        request = rt.input(original)
        original["messages"].clear()
        self.assertTrue(request.value["messages"])
        result = rt.llm(("sample", 0), request)
        shared_reply["content"]["items"].append(2)
        exposed = result.value
        exposed["content"]["items"].append(3)
        self.assertEqual(result.value["content"], {"items": [1]})
        with self.assertRaises(TypeError):
            self.store.nodes[result.node].output["content"]["items"] = ()
        rt2 = Runtime(self.store, spec, self.live,
                      lambda request: self.fail("Lost saved model sample"),
                      cache_only=False, mode="test")
        reused = rt2.llm(("sample", 0), rt2.input(request.value))
        self.assertEqual(reused.value["content"], {"items": [1]})

    def test_cached_null_is_a_value_and_can_be_reused(self):
        spec = self.store.load(self.workflow)
        calls = []

        def returns_none(value):
            calls.append(value)
            return None

        with patch.dict(PURE, {"returns_none@test": returns_none}):
            rt = Runtime(self.store, spec, self.live, self.model,
                         cache_only=False, mode="test")
            one = rt.pure("returns_none@test", rt.input(1))
            two = rt.pure("returns_none@test", rt.input(1))
            self.assertIsNone(one.value)
            self.assertIsNone(two.value)
            self.assertEqual(calls, [1])
            self.assertEqual(self.store.nodes[two.node].status, "REUSE")

    def test_unretained_and_foreign_refs_cannot_enter_an_attempt(self):
        spec = self.store.load(self.workflow)
        rt = Runtime(self.store, spec, self.live, self.model,
                     cache_only=False, mode="test")
        ref = rt.input(model_reply("done"))
        other = Runtime(self.store, spec, self.live, self.model,
                        cache_only=False, mode="test")
        before = len(self.store.nodes), len(self.store.pure_memo)
        with self.assertRaises(ValueError):
            other.pure("decode@1", ref)
        self.assertEqual((len(self.store.nodes), len(self.store.pure_memo)), before)
        foreign_store = Store()
        foreign_store.register(spec)
        foreign = Runtime(foreign_store, spec, self.live, self.model,
                          cache_only=False, mode="test")
        foreign_ref = foreign.input(model_reply("foreign"))
        self.assertEqual(ref.node, foreign_ref.node)  # IDs alone are insufficient.
        with self.assertRaises(ValueError):
            rt.pure("decode@1", foreign_ref)
        foreign_store.close()

    def test_release_drops_one_workflows_ram_state_and_preserves_another(self):
        self.engine.prepare(self.workflow)
        external_refund(self.live, 40000)
        failed = self.engine.try_commit(self.workflow)
        self.engine.repair(failed.resume_state)
        self.engine.finish(self.workflow)
        second = make_spec("other-workflow")
        self.store.register(second)
        other = self.engine.prepare(second["id"])
        other_nodes = self.store.attempts[other.attempt].active_nodes.copy()
        self.store.release(self.workflow)
        self.assertNotIn(self.workflow, self.store.workflows)
        self.assertEqual(set(self.store.nodes), other_nodes)
        self.assertTrue(all(k[0] == second["id"] for k in self.store.llm_memo))
        self.assertEqual(self.store.resume_states, {})
        for n in self.store.nodes.values():
            self.assertTrue(n.parents <= other_nodes)
        self.assertEqual(total_refunded(self.live), 50000)
        # Re-registering the released task still finds the business commit receipt.
        self.store.register(make_spec(self.workflow))
        self.assertEqual(self.engine.try_commit(self.workflow).status, "already_committed")

    def test_agent_sql_cannot_end_transaction_or_write_runtime_receipt(self):
        spec = self.store.load(self.workflow)
        rt = Runtime(self.store, spec, self.live, self.model, cache_only=True, mode="test")
        self.live.execute("BEGIN IMMEDIATE")
        try:
            for sql in ["COMMIT", "DELETE FROM workflow_commits"]:
                with self.assertRaises(sqlite3.DatabaseError):
                    rt.sql(rt.input(sql_call("write", "bad", sql)))
            self.assertTrue(self.live.in_transaction)
        finally:
            self.live.rollback()

    def test_live_reads_see_concurrent_changes_to_unmodified_columns(self):
        rt = Runtime(self.store, self.store.load(self.workflow), self.live, self.model,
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

    def test_initial_execution_reads_commits_between_model_calls(self):
        peer = connect_business(Path(self.tmp.name) / "business.sqlite")

        class InterleavedModel(RefundModel):
            injected = False

            def __call__(model, request):
                response = super().__call__(request)
                if not model.injected and any(m.get("name") == "ticket" for m in request["messages"]):
                    external_refund(peer, 40000)
                    model.injected = True
                return response

        try:
            model = InterleavedModel(self.live)
            engine = Engine(self.store, self.live, model, check_refund_cap)
            prepared = engine.prepare(self.workflow)
            # Ticket was read before the peer committed, allowance after it.
            self.assertEqual(prepared.output["content"]["amount_cents"], 10000)
            self.assertEqual(total_refunded(peer), 40000)  # No local refund published.
            self.assertEqual(len(model.calls), 4)
            committed = engine.try_commit(self.workflow)
            self.assertEqual(committed.status, "committed")
            self.assertEqual(total_refunded(peer), 50000)
            self.assertEqual(len(model.calls), 4)
        finally:
            peer.close()

    def test_empty_final_buffer_rebuilds_writes_once_without_extra_llm_calls(self):
        self.engine.prepare(self.workflow)
        self.assertEqual(total_refunded(self.live), 0)
        final = self.engine.try_commit(self.workflow)
        # Preinstalling the completed preparation buffer would make the allowance
        # read include our own future refund and break this exact-request replay.
        self.assertEqual(final.status, "committed")
        self.assertEqual(self.store.llm_statuses(final.attempt), ["REUSE"] * 4)
        self.assertEqual(total_refunded(self.live), 40000)
        self.assertEqual(len(self.model.calls), 4)
        self.assertEqual(self.live.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 1)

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

    def test_predicate_read_detects_a_new_matching_row_during_final_replay(self):
        def model(request):
            self.assertFalse(self.live.in_transaction)
            seen = {m["name"]: m["result"] for m in request["messages"] if m["role"] == "tool"}
            if "matching" not in seen:
                return model_reply("Check for refunds", sql_call("read", "matching",
                    "SELECT id FROM refunds WHERE customer_id=? AND amount_cents>? ORDER BY id", "C7", 0))
            if "note" not in seen:
                note = "present" if seen["matching"]["rows"] else "absent"
                return model_reply(note, sql_call("write", "note", "UPDATE cases SET note=? WHERE id=?",
                                                  note, "T42"))
            return model_reply("complete")

        spec = make_spec("predicate-reader")
        self.store.register(spec)
        engine = Engine(self.store, self.live, model)
        engine.prepare(spec["id"])
        external_refund(self.live, 1000)
        failed = engine.try_commit(spec["id"])
        self.assertEqual(failed.status, "needs_repair")
        self.assertEqual(failed.missing_slot, ("agent_loop@1", 1))
        engine.repair(failed.resume_state)
        engine.finish(spec["id"])
        self.assertEqual(self.live.execute("SELECT note FROM cases").fetchone()[0], "present")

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

    def test_constraint_failure_during_flush_rolls_back_earlier_writes(self):
        def model(request):
            self.assertFalse(self.live.in_transaction)
            if any(m["role"] == "tool" for m in request["messages"]):
                return model_reply("complete")
            return model_reply("Stage two writes",
                sql_call("write", "first", "INSERT INTO outbox VALUES (?,?,?)", "first", "T42", "text"),
                sql_call("write", "invalid", "INSERT INTO refunds VALUES (?,?,?,?)", "bad", "T42", "C7", -1))

        spec = make_spec("constraint-failure")
        self.store.register(spec)
        engine = Engine(self.store, self.live, model)
        engine.prepare(spec["id"])
        with self.assertRaises(sqlite3.IntegrityError):
            engine.try_commit(spec["id"])
        self.assertFalse(self.live.in_transaction)
        self.assertEqual(self.live.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 0)
        self.assertEqual(total_refunded(self.live), 0)
        self.assertEqual(self.live.execute("SELECT COUNT(*) FROM workflow_commits").fetchone()[0], 0)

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--test", action="store_true", help="Run correctness checks")
    parser.add_argument("--directory", type=Path, help="Optional new directory for business databases only; Store always stays in RAM")
    args = parser.parse_args()
    if args.test:
        unittest.main(argv=[__file__], verbosity=2)
    else:
        run_demo(args.directory)
