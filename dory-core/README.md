# Dory core

Dory runs an agent workflow like one database transaction on PostgreSQL. A Dory workflow is a function whose step calls commit once, together, or not at all. There are two kinds of step call: db steps (SQL on the business database) and compute steps (no database access, usually one model call). This directory is the `dory` package: the runtime that runs such a workflow in attempts (prepare, then validate ⇄ repair) and commits it once.

It imports no agent framework. A framework hosts Dory through an adapter of its own, which calls the Dory Runtime interface:

| Host | Adapter |
| --- | --- |
| DBOS | `../dory-dbos`, `dbos/_dory_adapter.py` |
| LangGraph | `../dory-langgraph`, `dory_langgraph/_adapter.py` |

```bash
pip install -e dory-core       # imports as dory
```

## The Dory Runtime interface

`dory/_runtime.py` is the only way a host uses Dory. Every argument is a plain Python value or a Dory type:

| Call | What the host does with it |
| --- | --- |
| `DoryRuntime(settings)`, `migrate()`, `destroy()` | create the runtime from `DorySettings`, create the `dory_meta` tables, close it |
| `DoryRuntime.run(workflow_id, execution_id, name, function, args, kwargs, options, cancelled=...)` | call it in place of the workflow function, every time the host runs the workflow; it returns the committed output or raises `DoryError` |
| `DoryRuntime.run_async(...)` | the same for an async workflow function |
| `DoryRuntime.cancel(workflow_id)` | mark the workflow CANCELLED, so that no execution can commit it |
| `DoryRuntime.input_digest(args, kwargs)` | the digest of a workflow input, for a host that derives workflow IDs from it |
| `in_attempt()` | whether an attempt is running in this context |
| `current_workflow_id()` | the workflow ID of the running attempt |
| `run_db_step(name, invoke, args, kwargs, database_url, parents=None)` | a db step the running function called; `invoke(session, args, kwargs)` runs it on a session Dory controls |
| `run_compute_step(name, options, fn, args, kwargs, retry, parents=None)` | a compute step the running function called |
| `refuse(operation)` | any other operation of the host the function started; raises `DoryError` UNSUPPORTED |

`parents` names the earlier steps whose outputs or database writes the call reads, by step name, each meaning the latest call of that name in the run; `[]` for none, and None, the default, for every earlier step. When validate finds a deviation, the deviated step and its descendants are affected: validate skips them and goes on, and repair claims the steps that are not affected, runs the affected db steps again, and lets an affected compute step reuse its output when its input did not change.

The host also decides the two identities: the workflow ID, the same in every execution of the workflow (it commits at most once), and the execution ID, new for every execution (the newest one owns the workflow). When `run` raises `DoryError` with reason `UNKNOWN_OUTCOME`, Dory could not tell whether the workflow committed; the host runs it again later under the same workflow ID, and that execution returns the committed outcome or commits it once.

## Modules

| Module | Contents |
| --- | --- |
| `_runtime.py` | the interface above |
| `_lifecycle.py` | the lifecycle controller: takes the workflow, runs attempts, keeps the budgets |
| `_attempt.py` | one attempt: prepare, validate, repair |
| `_memo.py` | the memo: every step call's input and output by step_id, in memory |
| `_binding.py` | the business database: V, the transactions outside V, the controlled session, the commit guard |
| `_status.py` | `dory_meta.workflow_status`: execution IDs, budgets, the outcome |
| `_codec.py`, `_langchain.py` | the canonical encoding of inputs and results, and the projection rules (LangChain objects among them) |
| `_contract.py` | a compute step's contract version: declared, or a digest of its code |
| `_config.py` | `DorySettings` and their defaults |
| `_fake_llm.py` | `FakeLLMServer`, an OpenAI-compatible fake model server for examples and tests |

Dory logs what each workflow and attempt does to the `dory` logger at DEBUG, one line per event, each starting with `Dory <workflow ID>`.

The tests run through a host: see `../dory-dbos/README.md` and `../dory-langgraph/README.md`.
