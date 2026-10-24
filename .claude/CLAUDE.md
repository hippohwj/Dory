# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository holds

- `dory-core/`, `dory-dbos/` and `dory-langgraph/`: **Dory**, the current work (on `main`). Dory was called AoD until 2026-10-21; older files and the design documents up to 1.7 keep that name.
- `workspace/CLAUDE.md`: the guide for the wider design workspace (design-document sources, feasibility probes, an upstream DBOS checkout). Those pieces are not in this repository.
- `CRMArena/`, `tau-bench/`, `AoD_Refund_DAG_Demo.py` with the top-level `README.md`: separate work. This file is about Dory.

## Dory

Dory runs an agent workflow like one database transaction on PostgreSQL. The runtime is the `dory` package in `dory-core/` (the distribution has the same name); it imports no agent framework. Agent frameworks host it side by side, each through an adapter of its own that is the only place touching both that framework and Dory:

- `dory-dbos/` is the `dbos` package of dbos-transact-py 61426cb (installs as `dbos`, version `3.3.0a9+dory`) with `dbos/_dory_adapter.py`. An application writes plain DBOS: `DBOSConfig["dory"]` (business database, tenant, budgets), `@DBOS.workflow(dory=True)`, `@DBOS.step(dory=True)` for model calls (compute steps), and unchanged `@ds.transaction()` + `ds.sql_session()` for SQL (db steps). Inside a Dory workflow DBOS writes no step checkpoints.
- `dory-langgraph/` is the `dory_langgraph` package (`dory_langgraph/_adapter.py`); LangGraph itself is unchanged. An application marks nodes with metadata `{"dory": "db"}` (SQL through `dory_langgraph.sql_session()`) or `{"dory": "compute"}` (model calls), and wraps the compiled `StateGraph`: `dory_langgraph.graph(compiled, DoryRuntime(settings))`. Each invoke is one Dory workflow.

Each host has `examples/refund_agent.py`, DBOS's reliable-refunds-langchain case with the same six steps (the DBOS one computes the cap in a Dory operation, `apply_cap`), on PostgreSQL by default (database `refund_demo`, reached through `PGHOST`/`PGPORT`/`PGUSER`/`PGPASSWORD`).

An attempt runs **prepare** (the workflow function runs outside V; each db step runs in a new SERIALIZABLE transaction that first re-executes this run's earlier db steps and is then rolled back; compute steps run outside any transaction; every call goes into the memo), then **validate** (a short SERIALIZABLE transaction V replays the memo's db steps with their recorded inputs and takes the compute steps' recorded outputs; a step that misses makes its descendants affected, validate skips them and goes on; if every result matches, the business writes and the outcome commit together). On deviations V is rolled back and **repair** reruns the function outside V on a new memo: steps the deviations do not affect claim their old entries, affected db steps run again, and an affected compute step reuses its old output when its input is unchanged; then validate runs again. After `max_validations` failed validates a new attempt starts from prepare; past `max_attempts`, the step budget or the deadline the workflow fails.

`dory-core/README.md` describes the Dory Runtime interface; `dory-dbos/README.md` and `dory-langgraph/README.md` describe each host (configuration, deployment, every test file), and their `examples/README.md` run the example on PostgreSQL step by step.

## Commands

From `dory-dbos/` (DBOS) or `dory-langgraph/` (LangGraph); the tests run through a host:

```bash
pip install -e ../dory-core -e . pytest pytest-timeout langchain-openai   # dory-langgraph also needs langgraph 1.2
PYTHONPATH=$PWD python -m pytest -q tests                    # SQLite only; the PostgreSQL tests skip
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB PYTHONPATH=$PWD python -m pytest -q tests
DORY_LOG_LEVEL=DEBUG ...                                     # Dory's events, one line each: "Dory <workflow ID> ..."
```

In `dory-dbos/`, `PYTHONPATH` makes the vendored `dbos` shadow an installed upstream one. The PostgreSQL database must be disposable. Most tests use a schema and tenant of their own; each host's example test creates and drops a database of its own, so its role needs CREATEDB.

## Decisions

Keep new code and docs to these.

- **Built into each framework.** Dory is built into agent workflow frameworks, DBOS and LangGraph today and more later ("Dory 内置在 DBOS 中", "也内置在 LangGraph 中"), each directly through an adapter of its own around the shared `dory` core; LangGraph is never layered on DBOS, and neither framework is changed for the other. Agent developers write plain DBOS or plain LangGraph code and never see transactions. An MCP gateway mode was rejected.
- **The LangGraph boundary.** One invoke of a wrapped compiled `StateGraph` is one Dory workflow. A node is a step: metadata `{"dory": "db"}` or `{"dory": "compute"}` (or `{"kind": "db" or "compute", "version": ...}`, version for compute nodes); one node never both writes SQL and calls a model; other nodes, edges and reducers are workflow code. A compute node's `retry_policy` becomes Dory's. The nodes of a super-step run one at a time in LangGraph's task order on the invoking thread (true parallelism would need step keys carrying LangGraph's task path). While an invoke runs the graph uses a checkpointer of its own; the thread gets the committed state as one checkpoint. The workflow ID is `dory_workflow_id`, or thread + start checkpoint + input digest, or a calling graph's thread + task; the execution ID is new per invoke. Refused: `interrupt()`, `sql_session()` outside a db node, stores, caches, subgraphs, node interrupts. Only sync `invoke` so far.
- **The memo.** One per attempt, one entry per step_id, no versions: each run writes it anew. A call is compared only with the old entry at its own position, never looked up by input elsewhere. It lives in process memory only; persisting it is future work. Reusing recorded compute results in a new prepare is an optional optimization (design §7.4) and is not implemented.
- **Everything SERIALIZABLE.** Every business transaction Dory opens is SERIALIZABLE; V and a transaction outside V differ only in how they end. Reading this run's own writes outside V is required (without it repair keeps reading stale values). A local write buffer that would avoid re-executing earlier db steps is an optional optimization (design §4.10) and is not implemented.
- **Execution ID, no lease.** The host decides who runs a workflow. Dory stores the execution ID (DBOS's `owner_xid`; a new UUID per LangGraph invoke) in `dory_meta.workflow_status` and checks it when reserving budget and at V's commit; a replaced execution cannot commit.
- **Host-neutral core.** The `dory` package imports no agent framework. Its interface (`_runtime.py`: `DoryRuntime.run`, `cancel`, `input_digest`, `run_db_step`, `run_compute_step`, `in_attempt`, `current_workflow_id`, `refuse`) takes plain values and Dory types; the current attempt is a Dory context variable. In the core the step kinds are db step and compute step, and the execution token is execution_id; DBOS terms (workflow, transaction, step, attempt) everywhere else.
- **Lineage decides what repair runs again** (decided 2026-10-24, like Spark's RDD lineage). No call names its parents, and workflow code stays as it is without Dory (the user requires compatibility). A step call returns its result as a plain value; the attempt records, per run, which step call produced each result object and the objects inside it, by identity (`dory-core/dory/_origins.py`). The steps the objects in a later call's arguments came from (through tuples, lists, dicts and sets) are its parents; a result's object fields are recorded with it (a reply's `content`), but arguments are not looked up through the fields of other objects, since an object the workflow code builds shares constants with recorded ones; the step function gets plain values. Python shares small ints, one-character strs, None and booleans, so results that would be shared ints or strs come back as `TrackedInt`/`TrackedStr` (equal, with an identity of their own); None and booleans carry no lineage. A value computed from results carries no lineage, as with an RDD's collected data, unless a Dory operation computed it (an operation reads generators, maps and other iterators in its arguments first, so their items count) (`dory-core/dory/_ops.py`: `@dory.op` on a pure function, and ready-made `dory.min`, `max`, `sum`, `abs`, `round`, `len`, `sorted`, `divmod`, `pow`, `int`, `float`, `str`, `add`, `sub`, `mul`, `truediv`, `floordiv`, `mod`, `neg`, `format`, `join`): its result counts as coming from the steps of its arguments; operations are not steps (no memo entry, no budget) and are plain calls outside a Dory workflow and in step functions. A db step also has the run's previous db step as a parent, because it may read that step's rows (Dory parses no SQL). LangGraph nodes pass data through the state, so the adapter gives a node the step nodes that wrote the keys of the state it gets (the whole state, or its `input_schema`), passing writers through workflow-code nodes; hosts add parents as step keys and read a result's steps with `sources_of`. A first step has no parents (Nil). A step is affected when it deviated or a parent is affected, whatever the parents' new results. validate skips affected steps (every db step after a missed one) and goes on; repair claims the steps that are not affected, runs affected db steps again, and lets an affected compute step reuse its old output when its input is unchanged (reuse is core design, not an optimization, and only in repair). In the implementation a call whose input changed also counts as affected, so lineage that is not tracked costs work, not correctness; this is not in the design docs.
- **Commit guard.** A raw `COMMIT` in a db step's SQL is stopped at the database: each business transaction holds two equal rows under a deferred unique constraint that only Dory clears before committing V. It is an implementation detail: code docstrings and the README describe it, the design documents do not.
- **Failures.** Dory's own DoryError fails the run even if the workflow function catches it. Every try of a compute step takes budget; an oversized result fails at once (SIZE_LIMIT). A failed compute step reaches the function as ComputeStepError built from canonical fields only.
- **Unknown commit outcome.** When V's COMMIT or ROLLBACK loses its connection, Dory ends V's server session to learn the outcome. If it is still unknown, the DBOS workflow stays PENDING and is re-enqueued after `recovery_delay_seconds`; a LangGraph invoke raises it, and the caller invokes again with the same thread and input. A second execution in the same process waits for the first.
- **Marking and retries.** A Dory workflow refuses a step that is not marked as a compute step (`@DBOS.step` without `dory=True`): Dory cannot tell a step with side effects from one whose output depends only on its arguments, so the developer says so. A compute step's own retry options win (DBOS's `@DBOS.step` options, a LangGraph node's `retry_policy`); one without retries gets `DorySettings["compute_retry"]` (`max_attempts`, `interval_seconds`, `backoff_rate`), which the application sets once.
- **Contract version.** `@DBOS.step(dory=True)` (or a LangGraph compute node) marks a compute step; a version is optional. Without one Dory uses a digest of the function's code (bytecode, constants such as prompt strings, names, plain defaults), which the memo compares with the step's name and canonical input. A step that depends on something outside its code (a prompt file, a model chosen by configuration) declares `dory={"version": "..."}`. Within one attempt the version cannot change; it matters once the memo is persisted.
- **Model calls.** Dory calls no model itself: a compute step does, through a real client, over any OpenAI-compatible API. DBOS has no model API of its own, so the DBOS example calls the `openai` client in `@DBOS.step(dory=True)` and passes the model's name as an argument; the LangGraph example uses LangChain's `ChatOpenAI`, LangGraph's own model interface. The DBOS example keeps its fake model server in `refund_model.py`, so it differs from plain DBOS only in `DBOSConfig["dory"]` and `dory=True` (the diagrams doc shows the two side by side). By default they start `dory.FakeLLMServer`: an OpenAI chat completions server in the process, with scripted answers, a model's latency, injectable HTTP errors (`fail_next`) and a request log. `DORY_LLM_BASE_URL`, `DORY_LLM_API_KEY` and `DORY_LLM_MODEL` switch to a real model. Tests always use the fake server.
- **Scope.** SQLite stays allowed as the test and example backend. The business database engine is configurable (`engine_kwargs`, with DBOS's pool defaults on PostgreSQL).
- **Open.** Metrics or structured logs beyond the DEBUG events, CI, and release/versioning have not been asked for yet.

## Design documents

They live in Claude Docs, in Simplified Chinese:

- Detailed design 1.7: https://claude.ai/code/artifact/87ebcf7d-dafc-48b1-ac5d-a797761f94c7
- Review edition 1.7, which the user exports to Word for reviewers: https://claude.ai/code/artifact/701c885a-bf4f-4c41-b197-c5c9070f13e1
- Class and sequence diagrams ("Dory in Agent Workflows：类图与时序图"; it was "Dory in DBOS" until 2026-10-22, and the artifact's own gallery title still is): https://claude.ai/code/artifact/f881d088-c271-4577-8221-f53959828618. Two tabs: "Dory 与 DBOS" (the core and DBOS) and "LangGraph"; their code blocks are the example files verbatim, so change them together

The diagrams doc already uses the name Dory and the host-neutral interface. The detailed design and the review edition still say AoD and take these at 1.8, after the reviewer agrees. The code is ahead of all three in places: the controlled session's details, async workflows and parallel groups, the unknown-outcome handling, `engine_kwargs` and the DEBUG events. The diagrams doc describes Dory as built into each agent workflow framework, DBOS and LangGraph today ("Dory 内置在 DBOS 中", "也内置在 LangGraph 中"), with both in its core class and sequence diagrams; the detailed design and the review edition still say LangGraph only calls Dory workflows (§6.4). For now, don't change the design documents unless asked, and discuss review comments before changing anything.

When a document is revised:

- Raise its version: the title heading and the doc and tab names.
- Write it as a standalone design: no comparison with earlier versions and no change log.
- Keep the review edition readable in about 20 minutes, figures included.
- Keep optimizations out of the core design, in their own marked sections.
- Explain the algorithm without engineering detail, but keep the class and sequence diagrams.
- Revise only in Claude Docs. Don't export a docx unless asked, and never overwrite a docx that holds reviewer comments.

## Working conventions

- Python only.
- Commit and push only when asked.
- Pushed files and commit messages must not mention anyone's local environment: absolute paths, user names, hosts, containers and ports, venvs, installed tools.
