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
| Mark the model calls | `@DBOS.step()` becomes `@DBOS.step(aod={"kind": "compute", "version": v})` |

Database access stays the same: `@ds.transaction()` functions with SQL run through `ds.sql_session()`. Inside an AoD workflow these are db steps. They run in a savepoint of AoD's single SERIALIZABLE transaction, not in a transaction of their own. Everything the workflow writes commits once, after validation, or not at all.

## What AoD changes in DBOS

| File | Change |
| --- | --- |
| `dbos/_aod/` (new) | The AoD runtime: lifecycle controller, round (prepare → validate → repair), step log, local write buffer, memo, execution rights, canonical encoding, database binding |
| `_core.py` | The workflow body of an AoD workflow goes to the AoD runtime. Inside an AoD round, `@DBOS.step` and `DBOS.run_step` go to the round |
| `_datasource.py` | Inside an AoD round, `run_tx_step` goes to the round as a db step |
| `_context.py` | `DBOSContext.aod` holds the running round. Taking a function id during a round is refused, which stops every other DBOS operation (child workflows, send, sleep, ...) before it has any effect |
| `_dbos.py`, `_dbos_config.py`, `_registrations.py` | The `aod` options on `DBOS.workflow` and `DBOS.step`, the `aod` config entry, the runtime started at launch, and cancellation that bumps the AoD epoch |

The request and memo stores are still in-memory fakes; the `aod_meta` tables are defined but not used yet.
