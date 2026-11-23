# Task 8 on the OpenAI Agents SDK: design

The Task 8 concurrency benchmark (Task 8 Concurrency Benchmark: Design) on the OpenAI Agents SDK: the workload and the metrics stay as they are, the agent is written with the SDK, Dory comes in through `dory-openai-agents`, and the model is the fake LLM.

## Scope

- Unchanged: the data and the fixture (the template database, fixture version 5, the manifest, h and the zipf assignment), the SQL of the four database tools, each request's deadline, the business check and the consistency check, the format of records and summaries, the stages.
- Changed: a request is no longer a function of eight fixed steps (`task8_body`) but an SDK agent whose model decides step by step which tool to call; DBOS is not used.
- The methods are still four: plain, long-ssi, dory, dory-facts.
- Databases: PostgreSQL and SQL Server, chosen by `TASK8_DATABASE_URL`. On SQL Server long-ssi is Long-2PL.

## A request

The agent has four function tools; its input is the customer ID and the request's text. A request is 5 model calls and 4 tool calls, about 5d without conflicts (d is the time of one model call):

| # | Step | Kind | Data it touches |
| --- | --- | --- | --- |
| 1 | Model: ask for the customer's profile (lookup_user) | model call | |
| 2 | `get_user_details` | tool | the customer's own profile and payment methods |
| 3 | Model: pick the earlier reservation (pick_history) | model call | |
| 4 | `get_reservation_details` | tool | the customer's own earlier reservation |
| 5 | Model: decide the search (search_params) | model call | |
| 6 | `search_direct_flight` | tool | hot read: the seats of this date |
| 7 | Model: confirm the booking (confirm_booking) | model call | |
| 8 | `book_reservation` | tool | hot write: the seats; the customer's new reservation and certificate |
| 9 | Model: reply to the customer (final_response) | model call | |

Step 1 is extra: the DBOS versions read the profile in code and make 4 model calls. When the model decides not to book (no seats, for example), step 7 is the reply and steps 8 and 9 do not happen; when the tool refuses the booking, it returns the reason to the model and the request ends as rejected.

## Methods

```
step         model  user        model  history     model  search      model  book        model  validate
plain               [commit]           [commit]           [commit]           [commit]
long-ssi            [============ one transaction, open until the final reply, then committed ============]
dory                (rolled back)      (rolled back)      (rolled back)      (rolled back)      [replay and commit]
```

| Method | How it runs | Database tools | On a conflict |
| --- | --- | --- | --- |
| plain | `Runner.run` | each call a SERIALIZABLE transaction of its own, committed when it has run | only this tool call is tried again |
| long-ssi | the whole `Runner.run` inside one SERIALIZABLE transaction | all use this transaction's session | rolled back, and the whole run starts again |
| dory | `DoryRunner.run` | `@db_tool`, each call a db step | validate misses, and repair runs only the affected steps again |
| dory-facts | as dory, with `RunConfig.call_model_input_filter` | as dory | as dory; the two model calls after the search see only `{flight_number, price, seats_for_2, seats_for_1}` and are reused when their input is unchanged |

- The two baselines wait between tries as DBOS does: 1 ms at first, times 1.5 each time, 2 s at most, no jitter.
- Each request has one deadline. plain and long-ssi check it at the start of every tool call and set the statement timeout from it; for Dory it is `deadline_seconds`, and the other limits are the DBOS version's (`max_attempts` 1000, `max_step_executions` 100000, `progress_stall_seconds` equal to the deadline).
- dory-facts' projection is done in workflow code (the model input filter); the search tool's result still holds the full seat counts, so the consistency check works as before.
- The baselines' tools are async functions that run their SQL on the worker's thread; the SDK would move a sync tool to another thread, and the request's connection belongs to the worker's thread. Dory's tools are sync functions (`db_tool` requires it).
- A booking is refused before anything is written, so it leaves no trace under any method: in the baselines the tool returns `{"error": ...}`, under Dory it is the db step's error result, turned into the same text for the model.

## The model

- Each method process starts a `dory.FakeLLMServer`, which answers through OpenAI's chat completions interface.
- It looks only at the conversation in the request: the number of tool results tells it which step this is, `task8_common.scripted_answer` gives the answer, and it returns it as a tool call; the last step returns the reply text. Tool results are JSON text.
- A call takes at least d (`TASK8_REASONING_SECONDS`), within the request's deadline.
- Model calls are counted and timed where the request is really sent, so a call Dory reuses is not counted. A record's `reasoning` has five stages: `lookup_user` and the earlier four.
- Each worker thread has its own event loop and model client; the clients are made before the workers are released.
- A connection error, 429 or 5xx is tried again by the DBOS version's rule: up to `TASK8_LLM_MAX_RETRIES` times, 1, 2, 4... seconds apart, within the request's deadline; a call counts once however often it is tried.
- With `TASK8_LLM=real` a real model takes its place (the same agent and tools), for later use.

## Code

All new files; the existing Task 8 files are unchanged:

| File | What it holds |
| --- | --- |
| `src/premise_bench/task8_agents.py` | the agent and its four tools (SQL from `task8_common.TOOLS`), the fake LLM's answers, the four methods, one run's lifecycle (reset the business database, the connection pool, the fake server, `run_workers`, Dory's event counts), the command line (`--variant plain\|long-ssi\|dory\|dory-facts`) |
| `src/premise_bench/task8_agents_compare.py` | `task8_compare`'s matrix, stages and summary with the four methods above; the same files in the output directory, `--llm fake` by default, default directory `results/task8-agents-<time>` |
| `tests/test_task8_agents.py` | the tests below |

Reused unchanged: `task8_common` (the fixture, the manifest, the tools' SQL, `run_workers`, the two checks, records and traces), `task8_compare`, `task8_mssql`.

```bash
# from tau-bench/
PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-dbos:../dory-core \
    python -m premise_bench.task8_agents_compare run --llm fake \
    --workers 4 --policies hotspot:1 --reasoning-seconds 0.2 --requests-per-worker 2
```

A record has no DBOS workflow status: the Dory methods take `dory_meta.workflow_status`, the two baselines how each request ended in this process.

## Tests

`tests/test_task8_agents.py`, with the fake LLM; all four methods run in the test process (no DBOS, so one process can run several methods). PostgreSQL through `TAU2_POSTGRES_*`; with `TASK8_DATABASE_URL` set they run on SQL Server; the database is `tau2_task8_agents_test`.

1. One worker: each request makes 5 model calls and 4 tool calls, and every effect of the booking passes the business check and the consistency check.
2. Each of the four methods with 4 workers x 2 requests on private inventory: the business tables are the same at the end.
3. An injected conflict (after a request's search, another booking commits on the same flight and date): plain reruns no model call; long-ssi the 4 before the booking; dory keeps the 3 before the search and reruns the 2 after it; dory-facts reruns none.
4. Capacity: 3 seats and 4 requests for two passengers: exactly one is booked, the others are rejected.
5. 4 workers x 2 requests, h = 1: the run is valid, and long-ssi, dory and dory-facts pass the consistency check.
6. At the deadline a request ends cleanly as timed_out and leaves no transaction behind.
7. The runner: `task8_agents_compare` runs a small matrix, one process per method, and all four runs are valid.
8. The model returns 503 once: the call is tried again after a second and counted once, and the request is booked as usual.
9. 48 workers send their first model call at the same moment: all succeed, with no retry.

Two things differ on SQL Server: long-ssi holds read locks, so the injected booking cannot commit and item 3 is not run for long-ssi; a Dory run may end early at the booking's lock-wait timeout, so the last model call happens less often than the booking is confirmed.
