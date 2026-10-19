# AoD in DBOS

AoD is built into the DBOS Python SDK. This directory is that SDK: the `dbos` package of [dbos-transact-py](https://github.com/dbos-inc/dbos-transact-py) at 61426cb (MIT, see `LICENSE`), with AoD added. It installs as `dbos` and replaces the upstream package.

```bash
pip install -e aod-dbos langgraph
cd aod-dbos/examples && python refund_agent.py
```

Only the package was copied; DBOS's tests, CI and docs were not.

## Writing an agent

An AoD application is an ordinary DBOS application with three changes:

| Change | Code |
| --- | --- |
| Configure AoD | `DBOS(config={..., "aod": {"database_url": DSN, "tenant_id": "shop"}})` |
| Mark the agent workflow | `@DBOS.workflow()` becomes `@DBOS.workflow(aod=True)` |
| Mark the model calls | `@DBOS.step()` becomes `@DBOS.step(aod={"version": v})` |

Database access stays the same: `@ds.transaction()` functions with SQL run through `ds.sql_session()`. Inside an AoD workflow such a transaction runs in a savepoint of AoD's single SERIALIZABLE transaction, not in a database transaction of its own. Everything the workflow writes commits once, after validation, or not at all.

AoD uses DBOS's terms. A workflow calls steps; an `@ds.transaction()` function is a transaction, the kind of step that accesses the database, and an `@DBOS.step()` function is a step. Each call is one step of the workflow. AoD records every call's input and output in `aod_meta.step_outputs` instead of a DBOS checkpoint,. The record is the run's history; nothing is looked up from it.

## How an AoD workflow runs

1. **prepare** runs the workflow function outside V. Each transaction runs in a new database transaction that first re-executes the run's earlier transactions, so it sees the run's own writes, and is then rolled back; steps execute with no database transaction open. The calls form a trace.
2. **validate** opens V, a short SERIALIZABLE transaction, replays the trace's transactions and compares each result with the recorded one. If all match, it commits V with the workflow's outcome.
3. Otherwise V is rolled back and **repair** runs the function again outside V: the calls before the first difference are taken from the trace, and every call from there on executes again. Then validate runs again.

After `max_validations` failed validations the attempt ends and a new one starts with prepare, up to `max_attempts`.

## What AoD changes in DBOS

| File | Change |
| --- | --- |
| `dbos/_aod/` (new) | The AoD runtime: lifecycle controller, attempt (prepare, validate, repair), step log, step outputs, workflow status, canonical encoding, database binding |
| `_core.py` | The function of an AoD workflow goes to the AoD runtime. Inside an AoD attempt, `@DBOS.step` and `DBOS.run_step` go to the attempt |
| `_datasource.py` | Inside an AoD attempt, `run_tx_step` goes to the attempt |
| `_context.py` | `DBOSContext.aod` holds the running attempt. Taking a function id during an attempt is refused, which stops every other DBOS operation (child workflows, send, sleep, ...) before it has any effect |
| `_dbos.py`, `_dbos_config.py`, `_registrations.py` | The `aod` options on `DBOS.workflow` and `DBOS.step`, the `aod` config entry, the runtime started at launch, and cancellation that also marks the AoD workflow CANCELLED |

AoD keeps its own status row per workflow in `aod_meta.workflow_status` on the business database, because the outcome must commit in V together with the workflow's writes. The row holds the `owner_xid` DBOS gave the running execution; V checks it before committing, so an execution DBOS has replaced cannot commit.

The workflow status and step output stores are still in-memory fakes; the `aod_meta` tables are defined but not used yet.
