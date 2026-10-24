# Dory in LangGraph

LangGraph hosts Dory here, beside DBOS and not through it. A compiled `StateGraph` wrapped by `dory_langgraph.graph(...)` is a Dory graph: each invoke runs as one Dory workflow and commits once, like one database transaction, or not at all. LangGraph is not changed, and nothing of DBOS is used. The adapter, `dory_langgraph/_adapter.py`, is the only place where LangGraph's data meets Dory; it calls the Dory Runtime interface of the `dory` package in `../dory-core`.

```bash
pip install -e dory-core -e dory-langgraph    # LangGraph 1.2
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the graph, whose model nodes call a chat model over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the database, a second run, and a concurrent refund that makes validate miss and repair run.

## Writing an agent

A Dory graph is an ordinary LangGraph graph with three changes:

| Change | Code |
| --- | --- |
| Mark the nodes that use the database | `add_node("read_order", read_order, metadata={"dory": "db"})`; their SQL goes through `dory_langgraph.sql_session()` |
| Mark the nodes that call a model | `add_node("propose", propose, metadata={"dory": "compute"})` |
| Wrap the compiled graph | `agent = dory_langgraph.graph(builder.compile(checkpointer=...), DoryRuntime(settings))` |

```python
runtime = dory.DoryRuntime({"database_url": DSN, "tenant_id": "shop"})
runtime.migrate()                                  # the dory_meta tables, once

def read_order(state):                             # a db node: one db step
    row = dory_langgraph.sql_session().execute(
        text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"), {"id": state["order_id"]}
    ).one()
    return {"order": row._asdict()}

builder = StateGraph(RefundState)
builder.add_node("read_order", read_order, metadata={"dory": "db"})
builder.add_node("propose", propose, metadata={"dory": "compute"}, retry_policy=RetryPolicy(max_attempts=3))
...
agent = dory_langgraph.graph(builder.compile(checkpointer=InMemorySaver()), runtime, name="refund_agent")
agent.invoke({"customer_id": "c-17", "order_id": "o-42"}, {"configurable": {"thread_id": "refund-thread-1"}})
```

Dory's terms map onto LangGraph's:

| Dory | LangGraph |
| --- | --- |
| Dory workflow | one invoke of a Dory graph |
| workflow ID | `dory_workflow_id` in `configurable`, if given; otherwise the thread, the checkpoint the run starts from and a digest of the input (`<thread_id>/<checkpoint id or start>/<digest>`); in a node of another graph, that graph's thread and task; without a checkpointer or another graph, a new ID for every invoke |
| execution ID | a new one for every invoke |
| db step | one run of a db node |
| compute step | one run of a compute node |
| workflow code, run again in prepare and repair | the other nodes, the edges, the routing functions and the reducers |

A db node runs in a savepoint of Dory's single SERIALIZABLE transaction V, or outside V in a transaction that is rolled back; `sql_session()` is Dory's controlled session (design Appendix A.3), the same that DBOS's `ds.sql_session()` returns in a Dory workflow, and only a db node has one. A compute node may not use the database. Its input is the state it is given, and its contract version is a digest of the node function's code (design §7.1); a node whose answer depends on something else, such as a model chosen by configuration, declares a version: `metadata={"dory": {"kind": "compute", "version": "review-v2"}}`. A compute node's `retry_policy` becomes Dory's retry policy for the step (`max_interval` and `jitter` have no counterpart): every try counts against the step budget, and LangGraph never runs the node again on top. A compute node without one is retried as the setting `compute_retry` says, if the Dory settings have it. A node without a marking is workflow code: prepare and repair run it again, so it must give the same result for the same state.

Dory finds a node's parents itself (design §3.1). Nodes pass data through the state, so a node's parents are the step nodes that wrote, earlier in the invoke, a key of the state it gets: the whole state, or only the keys of its `input_schema` when that is a TypedDict. A state or `input_schema` that is a dataclass or a pydantic model gives the node an object, not a mapping, so its parents are the writers of every key. A key written by a node without a marking gets the writers of the state that node got, so lineage passes through workflow code. A db node also has the db node before it as a parent, since it may read that node's rows. When validate finds a deviation, it skips the deviated node's descendants and goes on; repair claims the nodes that are not affected and runs the affected ones again, and an affected compute node whose input did not change reuses its output. A node's input is the state it receives, so a change anywhere in that state counts as affected; `input_schema` narrows it to the keys the node reads.

The nodes of one super-step, parallel branches and `Send` targets alike, run one at a time, in LangGraph's task order, on the thread that invoked the graph, so every run numbers the steps the same way. A `ToolNode` marked as a db node runs its tool calls one at a time too.

## The thread's checkpoints

While an invoke runs, the graph runs on a checkpointer of its own that nothing else sees: prepare and every repair run it from the thread's latest checkpoint with the input. The thread's own checkpointer gets one checkpoint, the committed final state, written after the commit as the child of the checkpoint the run started from. So the next invoke on the thread starts from the committed state, and is a new workflow.

An invoke tried again before that checkpoint was written (after a crash, a lost reply, or `UNKNOWN_OUTCOME`) has the same thread, start checkpoint and input, so it gets the same workflow ID: Dory returns the committed outcome without running anything, or takes the workflow over and commits it once, and the checkpoint is written then. Once the checkpoint is written, the same input is the thread's next turn. A caller that needs one workflow across turns, such as one refund per request ID, gives `dory_workflow_id` itself.

A Dory graph called from a node of another graph gets its workflow ID from that graph's thread and task, so the node, run again when that graph resumes, reaches the same workflow.

## What a Dory graph refuses

While it runs: `interrupt()` (it waits for the outside world, which a transaction cannot) and `sql_session()` outside a db node. When it is wrapped: a store (its writes would not commit with the workflow), a cache or `cache_policy`, `interrupt_before` and `interrupt_after`, a subgraph as a node, a `retry_policy` on a node that is not a compute node or on the whole graph, and node metadata `"dory"` other than the markings above. Each fails with `DoryError` `UNSUPPORTED`.

Only `invoke` is supported: not `ainvoke` or `stream`, and the thread's checkpointer must be a sync one. `DoryGraph.cancel(workflow_id)` cancels a running workflow; LangGraph keeps no status of its own, so a workflow that has not started is not affected.

## Tests

`tests/` needs pytest and pytest-timeout, and langchain-openai for the cases that call a chat model over HTTP (`dory.FakeLLMServer`). They run on SQLite without any setup; set `DORY_TEST_DATABASE_URL` to the SQLAlchemy URL of a disposable PostgreSQL 16 database to run them on PostgreSQL too:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB python -m pytest -q tests
```

`tests/test_example.py` runs the example script as `examples/README.md` does, in new processes, on SQLite and on a new PostgreSQL database (the role must be allowed to create databases, otherwise that case is skipped), and the concurrent refund of its step 5. `tests/test_graph.py` covers a commit and its steps; a concurrent write that makes validate miss and repair run, with `ChatOpenAI` on the fake model server, whose request log shows that repair asks again only from the deviation on; an invoke tried again after the commit but before the checkpoint was written; the next turn of a thread; parallel nodes and `Send`, run one at a time on the invoking thread; what a Dory graph refuses; a compute node's `retry_policy`, and `compute_retry` for one without; a node's parents, the writers of the state keys it reads, through workflow code too, with which repair claims a node the deviation does not affect; a Dory graph called from a node of another graph that is resumed; a `ToolNode` as a db node; an explicit workflow ID; and a workflow cancelled while it runs.
