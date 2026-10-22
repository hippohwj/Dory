# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository holds

- `dory/` and `dory-dbos/`: **Dory**, the current work (on `main`). Dory was called AoD until 2026-10-21; older files and the design documents up to 1.7 keep that name.
- `workspace/CLAUDE.md`: the guide for the wider design workspace (design-document sources, feasibility probes, an upstream DBOS checkout). Those pieces are not in this repository.
- `CRMArena/`, `tau-bench/`, `AoD_Refund_DAG_Demo.py` with the top-level `README.md`: separate work. This file is about Dory.

## Dory

Dory runs an agent workflow like one database transaction on PostgreSQL. The runtime is the `dory` package in `dory/` (distribution `dory-core`); it imports no agent framework. `dory-dbos/` is the `dbos` package of dbos-transact-py 61426cb (installs as `dbos`, version `3.3.0a9+dory`) with Dory's DBOS adapter: `dbos/_dory_adapter.py` is the only place that touches both DBOS and Dory.

An application writes plain DBOS: `DBOSConfig["dory"]` (business database, tenant, budgets), `@DBOS.workflow(dory=True)`, `@DBOS.step(dory=True)` for model calls (compute steps), and unchanged `@ds.transaction()` + `ds.sql_session()` for SQL (db steps). Inside a Dory workflow DBOS writes no step checkpoints. `examples/refund_agent.py` is DBOS's reliable-refunds-langchain case, its model steps calling a chat model through LangChain's `ChatOpenAI`; `examples/refund_agent_langgraph.py` calls it from LangGraph.

An attempt runs **prepare** (the workflow function runs outside V; each db step runs in a new SERIALIZABLE transaction that first re-executes this run's earlier db steps and is then rolled back; compute steps run outside any transaction; every call goes into the memo), then **validate** (a short SERIALIZABLE transaction V replays the memo's db steps with their recorded inputs and takes the compute steps' recorded outputs; if every result matches, the business writes and the outcome commit together). On a deviation V is rolled back and **repair** reruns the function outside V: it claims the memo entries before the deviation and executes every call from it on, overwriting the memo, then validate runs again. After `max_validations` failed validates a new attempt starts from prepare; past `max_attempts`, the step budget or the deadline the workflow fails.

`dory-dbos/README.md` describes configuration, deployment and every test file; `dory-dbos/examples/README.md` runs the example on PostgreSQL step by step.

## Commands

From `dory-dbos/`:

```bash
pip install -e ../dory -e . pytest pytest-timeout          # langchain-openai and langgraph for the tests that need them
PYTHONPATH=$PWD python -m pytest -q tests                    # SQLite only; the PostgreSQL tests skip
DORY_TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB PYTHONPATH=$PWD python -m pytest -q tests
DORY_LOG_LEVEL=DEBUG ...                                     # Dory's events, one line each: "Dory <workflow ID> ..."
```

`PYTHONPATH` makes the vendored `dbos` shadow an installed upstream one. The PostgreSQL database must be disposable. Most tests use a schema and tenant of their own; `tests/test_examples.py` creates and drops databases of its own, so its role needs CREATEDB.

## Decisions

Keep new code and docs to these.

- **Plain DBOS for the application.** Agent developers write DBOS (and LangGraph) code and never see transactions. LangGraph is unchanged and only calls Dory workflows. An MCP gateway mode was rejected.
- **The memo.** One per attempt, one entry per step_id, no versions: repair overwrites from the deviation on. Nothing is ever looked up by input; validate compares the entry at the same position. It lives in process memory only; persisting it is future work. Reusing recorded compute results in a new prepare is an optional optimization (design §7.4) and is not implemented.
- **Everything SERIALIZABLE.** Every business transaction Dory opens is SERIALIZABLE; V and a transaction outside V differ only in how they end. Reading this run's own writes outside V is required (without it repair keeps reading stale values). A local write buffer that would avoid re-executing earlier db steps is an optional optimization (design §4.10) and is not implemented.
- **Execution ID, no lease.** DBOS decides who runs a workflow. Dory stores DBOS's `owner_xid` as the execution ID in `dory_meta.workflow_status` and checks it when reserving budget and at V's commit; a replaced execution cannot commit.
- **Host-neutral core.** The `dory` package imports nothing from DBOS. Its interface (`_runtime.py`: `DoryRuntime.run`, `run_db_step`, `run_compute_step`, `in_attempt`, `refuse`) takes plain values and Dory types; the current attempt is a Dory context variable. In the core the step kinds are db step and compute step, and the execution token is execution_id; DBOS terms (workflow, transaction, step, attempt) everywhere else.
- **Parents are for diagnosis.** A memo entry's parents (earlier results passed on by object identity) are never read by validate or repair.
- **Commit guard.** A raw `COMMIT` in a db step's SQL is stopped at the database: each business transaction holds two equal rows under a deferred unique constraint that only Dory clears before committing V. It is an implementation detail: code docstrings and the README describe it, the design documents do not.
- **Failures.** Dory's own DoryError fails the run even if the workflow function catches it. Every try of a compute step takes budget; an oversized result fails at once (SIZE_LIMIT). A failed compute step reaches the function as ComputeStepError built from canonical fields only.
- **Unknown commit outcome.** When V's COMMIT or ROLLBACK loses its connection, Dory ends V's server session to learn the outcome. If it is still unknown, the DBOS workflow stays PENDING and is re-enqueued after `recovery_delay_seconds`. A second execution in the same process waits for the first.
- **Contract version.** `@DBOS.step(dory=True)` marks a compute step; a version is optional. Without one Dory uses a digest of the function's code (bytecode, constants such as prompt strings, names, plain defaults), which the memo compares with the step's name and canonical input. A step that depends on something outside its code (a prompt file, a model chosen by configuration) declares `dory={"version": "..."}`. Within one attempt the version cannot change; it matters once the memo is persisted.
- **Model calls.** Dory calls no model itself: a compute step does, through a real client. The examples use LangChain's `ChatOpenAI` over any OpenAI-compatible API, with the model passed to the step as an argument. By default they start `dory.FakeLLMServer`: an OpenAI chat completions server in the process, with scripted answers, a model's latency, injectable HTTP errors (`fail_next`) and a request log. `DORY_LLM_BASE_URL`, `DORY_LLM_API_KEY` and `DORY_LLM_MODEL` switch to a real model. Tests always use the fake server.
- **Scope.** SQLite stays allowed as the test and example backend. The business database engine is configurable (`engine_kwargs`, with DBOS's pool defaults on PostgreSQL).
- **Open.** Metrics or structured logs beyond the DEBUG events, CI, and release/versioning have not been asked for yet.

## Design documents

They live in Claude Docs, in Simplified Chinese:

- Detailed design 1.7: https://claude.ai/code/artifact/87ebcf7d-dafc-48b1-ac5d-a797761f94c7
- Review edition 1.7, which the user exports to Word for reviewers: https://claude.ai/code/artifact/701c885a-bf4f-4c41-b197-c5c9070f13e1
- Class and sequence diagrams ("Dory in DBOS：类图与时序图"): https://claude.ai/code/artifact/f881d088-c271-4577-8221-f53959828618

The diagrams doc already uses the name Dory and the host-neutral interface. The detailed design and the review edition still say AoD and take these at 1.8, after the reviewer agrees. The code is ahead of all three in places: the controlled session's details, async workflows and parallel groups, the unknown-outcome handling, `engine_kwargs` and the DEBUG events. For now, don't change the design documents unless asked, and discuss review comments before changing anything.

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
