# Dory in LangGraph

A LangGraph graph runs here as one database transaction: each invoke commits once, at its end, or not at all. LangGraph hosts Dory beside DBOS and not through it. LangGraph is not changed, and nothing of another framework is used.

The adapter, `dory_langgraph/_adapter.py`, is the only place where LangGraph's data meets the core (`../dory-core`), and contains no protocol logic. It has the three steps of Section 6.2 of the paper "Observational Equivalence for Agent Workflows", one for each operation of the core:

| Step | In LangGraph | In the core |
| --- | --- | --- |
| the run loop, `DoryGraph.invoke` | the compiled graph's own `invoke`, on a copy of it | `run` |
| model calls, `model(llm)` | every call of a LangChain chat model, with everything the model is passed | `reason_call` |
| database tools, `@db_step` | a tool of a `ToolNode`, or a function that a node calls or that is a node | `data_call` |

```bash
pip install -e dory-core -e toolspec -e dory-langgraph    # LangGraph 1.2
```

`examples/README.md` runs the refund example on PostgreSQL step by step: the graph, whose model is called over the OpenAI API (a fake model server by default, or a real model), its log, what it leaves in the database, a second run, and a concurrent refund that changes a request and makes repair run.

## Writing an agent

A Dory graph is an ordinary LangGraph graph with three changes:

| Change | Code |
| --- | --- |
| Wrap the model | `llm = dory_langgraph.model(ChatOpenAI(model="gpt-4o"))`. It is still a `ChatOpenAI`, with `bind_tools()` and `with_structured_output()` |
| Mark the functions that use the database | `@db_step`, under `@tool` for a tool. They keep SQLAlchemy's own sessions |
| Wrap the compiled graph | `agent = dory_langgraph.graph(builder.compile(checkpointer=...), engine)` |

An agent whose model chooses the tools:

```python
engine = create_engine(DB_URL)
llm = dory_langgraph.model(ChatOpenAI(model="gpt-4o"))

@tool
@db_step                                            # this tool uses the business database
def read_order(order_id: str) -> dict:
    """The order's customer and its amount in cents."""
    with Session(engine) as session:
        return session.execute(
            text("SELECT customer_id, amount_cents FROM orders WHERE id = :id"), {"id": order_id}
        ).one()._asdict()

tools = [read_order, read_refund_total, create_refund]
bound = llm.bind_tools(tools)

def agent(state: MessagesState):
    return {"messages": [bound.invoke(state["messages"])]}

builder = StateGraph(MessagesState)
builder.add_node("agent", agent)
builder.add_node("tools", ToolNode(tools))
builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", tools_condition)
builder.add_edge("tools", "agent")

agent = dory_langgraph.graph(builder.compile(checkpointer=InMemorySaver()), engine)
agent.invoke({"messages": [("user", "Refund order o-42.")]}, {"configurable": {"thread_id": "t1"}})
```

A graph whose code fixes the order is the same: its nodes call `llm`, and a node that uses the database is marked itself (`examples/refund_agent.py`):

```python
@db_step
def read_order(state): ...                          # the whole node is one Data call
```

How the nodes are laid out makes no difference: one node may call the model twice, and a marked function three times. In the plain compiled graph the marks do nothing, and each function commits by itself.

| Piece | What it does |
| --- | --- |
| `graph(compiled, engine, *, tenant_id, name, compute_retry, **settings)` | the compiled graph as a Dory graph. `engine` is the application's engine, or the URL, of the business database: Dory runs its transaction there on connections of its own, and keeps `dory_meta.completion` there, made at the first invoke that has a workflow ID. Or a `Dory`, for graphs that share one. A workflow ID is unique in its `tenant_id` (`default` without one); `name` is the graph's in the log; `compute_retry` is below; the other keywords are Dory's settings (`K`, `deadline_seconds`, `repair_mode`, ...: `../dory-core/README.md`) |
| `invoke(input, config, *, step=None)` | runs the graph as one Dory workflow and returns the committed state. `step` is below (After a crash) |
| `cancel(workflow_id)`, `close()` | cancels a workflow that has not committed; closes the connections Dory keeps |
| `model(llm)` | the application's chat model for the nodes. Outside a Dory graph it is the model it was, but for LangChain's response cache, which it does not use |
| `@db_step`, `@db_step(predicate=..., bind=...)` | marks a function that uses the business database, and says what of its result the model gets (`toolspec.reduction`; `../dory-openai-agents/README.md`, Observation reduction) |
| `workflow_id()` | in a node or a tool: the invoke's workflow ID, as a key for what it writes |
| `sql_session()` | in a db step: Dory's transaction as a session, for a function that has none of its own |

Dory's terms map onto LangGraph's:

| Dory | LangGraph |
| --- | --- |
| Dory workflow | one invoke of a Dory graph |
| workflow ID | `dory_workflow_id` in `configurable`, if given; otherwise, with a checkpointer, the thread, the checkpoint the run starts from and a digest of the input (`<thread_id>/<checkpoint id or start>/<digest>`); in a node of another graph, that graph's thread and task; without any of these, none: Dory writes no record for the invoke, which cannot be cancelled or asked for again |
| Reason call | one call of a model from `model()`, named after the node; one call of a `ToolNode`'s tool that is not marked `@db_step` |
| Data call | one call of a function marked `@db_step`: a `ToolNode`'s tool, a function a node calls, or a node |
| workflow code, run to speculate, in every repair, and in V when a db step returned something else there | the rest of the nodes, the edges, the routing functions and the reducers |

## How an invoke goes

Dory first runs the graph outside V (speculate): every model call and tool call executes and goes into the trace. Then it runs the graph again inside one SERIALIZABLE transaction V (validate): the db steps run in V itself, and a model call takes the recorded response as long as its request is the same, byte for byte. When the graph ends, V commits. V skips the graph's own code as long as every db step returns what it returned outside V: the graph would then only ask the same and end in the same state again. V still executes every db step and takes every recorded response, and it begins again, running the graph, at the first db step that returns something else. At the first request that is another one V is rolled back, before the model is asked, and repair runs the graph outside V: the calls before that one take what they had in V, those from it on execute. Then it validates again. Outside V, Dory also runs the earlier db steps again before each new one and compares what they return, so a change is often found, and repaired, before the graph has ended (`early_validation`).

**The request** of a model call is everything the model is passed: its configuration, the messages (without their IDs, usage and response metadata, which a model does not read), the tools, the stop words and the other arguments. A streamed response reaches the node whole.

**A db step** runs in a savepoint of V, or outside V in a transaction that is rolled back. Its own `Session(engine)` is put on that transaction, and the session's commit and rollback end only a savepoint. What a marked function calls runs in its Data call. Its input is its arguments, without what LangGraph injects (the config, the runtime, the stream writer).

**Any other tool** of a `ToolNode` runs outside V only, and V takes its recorded result. Its request is the tool's name, the arguments the model sent and, for a tool that reads the state, the state. It may not use the business database. It has acted before the commit, also when the workflow then fails. A function that a node calls, that waits for a service and is neither a model nor a tool, can be a Reason call by itself: `core.reason_call(request, lambda: function(request))`, with the `Dory` given to `graph`.

**Workflow code** runs in every run of the graph, which may be one in V. So it gives the same result for the same input, does not wait for a service and does not touch the database.

**One at a time.** The nodes of one super-step, parallel branches and `Send` targets alike, and the tool calls of one turn run one after the other, in LangGraph's order, on the thread that invoked the graph, so every run numbers the calls the same way.

**Retries.** A node's `retry_policy` tries a model call or a tool that is no db step again inside its Reason call, and runs a node again whose own code raised (a reply that cannot be parsed). `max_interval` and `jitter` have no counterpart. `compute_retry` of `graph` (`{"max_attempts": 3, "interval_seconds": 1.0}`) is for the model calls of nodes without a policy. Give the client `max_retries=0`.

**Errors.** A tool's error is handled by its `ToolNode` as in LangGraph, and what the tool had written is undone. A conflict or a timing error of the database passes the application's handlers and goes to Dory.

**Callbacks** see the runs outside V, not one in V.

## The thread's checkpoints

While an invoke runs, the graph runs on a checkpointer of its own that nothing else sees: every run of it (outside V and in it) starts from the thread's latest checkpoint with the input. The thread's own checkpointer gets one checkpoint, the committed final state, written after the commit as the child of the checkpoint the run started from. So the next invoke on the thread starts from the committed state, and is a new workflow.

An invoke tried again before that checkpoint was written (after a crash, a lost reply, or `UNKNOWN_OUTCOME`) has the same thread, start checkpoint and input, so it gets the same workflow ID: Dory returns the committed output without running anything, or runs the workflow, and the checkpoint is written then. Once the checkpoint is written, the same input is the thread's next turn. A caller that needs one workflow across turns, such as one refund per request ID, gives `dory_workflow_id` itself.

A Dory graph called from a node of another graph gets its workflow ID from that graph's thread and task, so the node, run again when that graph resumes, reaches the same workflow.

## After a crash

Dory keeps nothing of a workflow that has not committed, so after a crash the same invoke runs from the start. A framework that makes workflows durable gives `invoke` its own step, and the workflow then goes on where it stopped (the paper's Section 3.5):

```python
def step(call, execute):              # call.position, call.name, call.digest
    found = load(call.position)       # what an earlier execution of this workflow recorded
    if found is not None and found["digest"] == call.digest:
        return found["result"]
    result = execute()                # JSON values
    save(call.position, {"digest": call.digest, "result": result})
    return result

agent.invoke(input, config, step=step)
```

- Every model call, db step and other tool that runs outside V, to speculate or in a repair, goes through the step. The next execution gets the recorded results of the calls that had completed and runs the others.
- A recorded result may be out of date. V runs every db step and compares every request as always, so nothing relies on it.
- An invoke with a step needs a workflow ID or a checkpointer: one that had committed before the crash returns what it committed.

## What a Dory graph refuses

| When | What |
| --- | --- |
| the graph is wrapped | a store (its writes would not commit with the workflow), a cache or `cache_policy`, `interrupt_before` and `interrupt_after`, a subgraph as a node, a `retry_policy` on the whole graph |
| it runs | a model that is not from `model()`; an async or event-stream call of a model; a conversation kept on the model's server (`previous_response_id`); `interrupt()`; a session on the business database outside a db step; an invoke of a Dory graph inside another's |
| a db step runs | a connection it opens itself, a session of another database, a commit or rollback of the whole transaction |

Each fails with `DoryError` `UNSUPPORTED`. `@db_step` marks sync functions only. `with_structured_output(..., include_raw=True)` runs the model on another thread and is refused too; without `include_raw` it works.

Only `invoke` is supported: not `ainvoke` or `stream`, and the thread's checkpointer must be a sync one. LangGraph keeps no status of its own, so `cancel` of a workflow that has not begun keeps it from committing later.

## Tests

`tests/` needs pytest and pytest-timeout, and langchain-openai for the cases that call a chat model over HTTP (`dory.FakeLLMServer`). Set `DORY_TEST_DATABASE_URL` to the SQLAlchemy URL of a disposable PostgreSQL 16 database and `DORY_TEST_MSSQL_URL` to that of a disposable SQL Server database; without them the cases run on SQLite only:

```bash
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB python -m pytest -q tests
```

| File | What it covers |
| --- | --- |
| `test_graph.py` | a commit and its calls; the same graph without Dory; a concurrent write that changes a request, with `ChatOpenAI` on the fake model server; an invoke tried again before the checkpoint was written; the next turn of a thread; parallel nodes and `Send`; what a Dory graph refuses; retries; a Dory graph in a node of another graph; an explicit workflow ID; an invoke without one; cancelling |
| `test_model.py` | `model()`: what stays of the model; streaming, callbacks, structured output, a rate limiter, LangChain's cache; what is part of the request and what is not; what a model call refuses; the whole response, kept |
| `test_projection.py` | what of LangChain's messages, models, tools and bindings counts when calls are compared (`dory_langgraph/langchain.py`) |
| `test_tools.py` | `@db_step`: a ReAct agent, and one whose read changes; a turn's calls one at a time; errors, and what the `ToolNode` makes of them; `interrupt()` in a tool; injected arguments and `Command`; a tool that reads the state; predicates and variables |
| `test_recovery.py` | an invoke that goes on after a crash with a framework's `step`; one that had committed; a recorded read that is out of date |
| `test_unchanged_run.py` | V skips the graph when nothing it read changed; the output, the thread's checkpoint and the variables in them |
| `test_example.py` | the example script as `examples/README.md` runs it, in new processes, on SQLite and on a new PostgreSQL database (the role must be allowed to create databases), and the concurrent refund of its step 5 |
| `test_mssql.py` | SQL Server (`DORY_TEST_MSSQL_URL`) |
