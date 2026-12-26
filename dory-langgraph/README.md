# Dory in LangGraph

LangGraph hosts Dory here, beside DBOS and not through it. A compiled `StateGraph` wrapped by `dory_langgraph.graph(...)` is a Dory graph: each invoke runs as one Dory workflow and commits once, like one database transaction, or not at all. LangGraph is not changed, and nothing of DBOS is used. The adapter, `dory_langgraph/_adapter.py`, is the only place where LangGraph's data meets Dory; it calls the interface of the `dory` package in `../dory-core`.

```bash
pip install -e dory-core -e dory-langgraph    # LangGraph 1.2
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the graph, whose model nodes call a chat model over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the database, a second run, and a concurrent refund that changes a request and makes repair run.

## Writing an agent

A Dory graph is an ordinary LangGraph graph with three changes:

| Change | Code |
| --- | --- |
| Mark the nodes that use the database | `add_node("read_order", read_order, metadata={"dory": "db"})`; their SQL goes through `dory_langgraph.sql_session()`, or through the application's own SQLAlchemy sessions on that database |
| Mark the nodes that call a model | `add_node("propose", propose, metadata={"dory": "compute"})` |
| Wrap the compiled graph | `agent = dory_langgraph.graph(builder.compile(checkpointer=...), dory.Dory(DSN), tenant_id="shop")` |

```python
core = dory.Dory(DSN)                              # once, for the business database

def read_order(state):                             # a db node: one Data call
    row = dory_langgraph.sql_session().execute(
        text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"), {"id": state["order_id"]}
    ).one()
    return {"order": row._asdict()}

builder = StateGraph(RefundState)
builder.add_node("read_order", read_order, metadata={"dory": "db"})
builder.add_node("propose", propose, metadata={"dory": "compute"}, retry_policy=RetryPolicy(max_attempts=3))
...
agent = dory_langgraph.graph(builder.compile(checkpointer=InMemorySaver()), core, tenant_id="shop", name="refund_agent")
agent.invoke({"customer_id": "c-17", "order_id": "o-42"}, {"configurable": {"thread_id": "refund-thread-1"}})
```

Dory's terms map onto LangGraph's:

| Dory | LangGraph |
| --- | --- |
| Dory workflow | one invoke of a Dory graph |
| workflow ID | `dory_workflow_id` in `configurable`, if given; otherwise the thread, the checkpoint the run starts from and a digest of the input (`<thread_id>/<checkpoint id or start>/<digest>`); in a node of another graph, that graph's thread and task; without a checkpointer or another graph, a new ID for every invoke |
| Data call | one run of a db node |
| Reason call | one run of a compute node; its request is the node's name and the state it gets |
| workflow code, run to speculate, in V and in every repair | the other nodes, the edges, the routing functions and the reducers |

A db node runs in a savepoint of Dory's single SERIALIZABLE transaction V, or outside V in a transaction that is rolled back; `sql_session()` is Dory's controlled session, and only a db node has one. A node may as well keep its own `Session(engine)`: Dory puts it on that transaction, and its own commit and rollback end only a savepoint. A compute node may not use the database. Its answer must depend only on the state it gets and its own code. A compute node's `retry_policy` becomes the retry policy of the call (`max_interval` and `jitter` have no counterpart), and LangGraph never runs the node again on top. A compute node without one is retried as the argument `compute_retry` of `graph` says (`{"max_attempts": 3, "interval_seconds": 1.0}`), if it is given. A node without a marking is workflow code: Dory runs it in every run of the graph, in V too, so it must give the same result for the same state and must not wait for a service.

A compute node's input is the state it is given: the whole state, or only the keys of its `input_schema`. Validate runs the graph again inside V, where the db nodes run in V itself and a compute node takes its recorded update as long as its input is the same, byte for byte. At the first compute node whose input is another one V is rolled back, and repair runs the graph outside V: the nodes before that one take what they had in V, and the nodes from it on run again. With Dory's setting `repair_mode = "selective_reuse"` a later compute node whose input is the recorded one keeps its update. So a compute node that is given less of the state is asked again less often: `input_schema` narrows it to the keys the node reads.

The nodes of one super-step, parallel branches and `Send` targets alike, run one at a time, in LangGraph's task order, on the thread that invoked the graph, so every run numbers the calls the same way. A `ToolNode` marked as a db node runs its tool calls one at a time too.

## The thread's checkpoints

While an invoke runs, the graph runs on a checkpointer of its own that nothing else sees: every run of it (outside V and in it) starts from the thread's latest checkpoint with the input. The thread's own checkpointer gets one checkpoint, the committed final state, written after the commit as the child of the checkpoint the run started from. So the next invoke on the thread starts from the committed state, and is a new workflow.

An invoke tried again before that checkpoint was written (after a crash, a lost reply, or `UNKNOWN_OUTCOME`) has the same thread, start checkpoint and input, so it gets the same workflow ID: Dory returns the committed output without running anything, or runs the workflow, and the checkpoint is written then. Once the checkpoint is written, the same input is the thread's next turn. A caller that needs one workflow across turns, such as one refund per request ID, gives `dory_workflow_id` itself.

A Dory graph called from a node of another graph gets its workflow ID from that graph's thread and task, so the node, run again when that graph resumes, reaches the same workflow.

## What a Dory graph refuses

While it runs: `interrupt()` (it waits for the outside world, which a transaction cannot) and `sql_session()` or a SQLAlchemy session on the business database outside a db node. When it is wrapped: a store (its writes would not commit with the workflow), a cache or `cache_policy`, `interrupt_before` and `interrupt_after`, a subgraph as a node, a `retry_policy` on a node that is not a compute node or on the whole graph, and node metadata `"dory"` other than `"db"` and `"compute"`. Each fails with `DoryError` `UNSUPPORTED`.

Only `invoke` is supported: not `ainvoke` or `stream`, and the thread's checkpointer must be a sync one. `DoryGraph.cancel(workflow_id)` cancels a running workflow; LangGraph keeps no status of its own, so a workflow that has not started is not affected.

## Tests

`tests/` needs pytest and pytest-timeout, and langchain-openai for the cases that call a chat model over HTTP (`dory.FakeLLMServer`). They run on SQLite without any setup; set `DORY_TEST_DATABASE_URL` to the SQLAlchemy URL of a disposable PostgreSQL 16 database to run them on PostgreSQL too:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB python -m pytest -q tests
```

| File | What it covers |
| --- | --- |
| `test_graph.py` | a commit and its calls; a concurrent write that changes a request, with `ChatOpenAI` on the fake model server; an invoke tried again before the checkpoint was written; the next turn of a thread; parallel nodes and `Send`; what a Dory graph refuses; retries; a Dory graph in a node of another graph; a `ToolNode` as a db node; an explicit workflow ID; cancelling |
| `test_example.py` | the example script as `examples/README.md` runs it, in new processes, on SQLite and on a new PostgreSQL database (the role must be allowed to create databases), and the concurrent refund of its step 5 |
| `test_mssql.py` | SQL Server (`DORY_TEST_MSSQL_URL`) |
