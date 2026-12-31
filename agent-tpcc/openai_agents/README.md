# agent-tpcc on the OpenAI Agents SDK

The TPC-C supply chain agent of `agent-tpcc/` as a program of the OpenAI Agents
SDK, run three ways, to make the results of the scripts one directory up again
with `dory-openai-agents`, and a fourth with views and handles. Nothing one
directory up is changed; this directory reads two files from there:
`mock_llm.py` (the mock model) and `eligible_customers.json` (the customers
that may be drawn).

| method | how the program runs | his script |
|---|---|---|
| `postgres` | the whole run in one SERIALIZABLE transaction; up to 3 retries, 1, 2, 4 s apart, 180 s an attempt | `dbos_agent_multi_baseline_thread_history.py`, `postgre_open_loop.py` |
| `nocc` | the SDK's `Runner`: each tool call a transaction of its own; retries as postgres | `dbos_agent_multi_nocc_thread_history.py`, `nocc_open_loop.py` |
| `dory` | a `DoryRunner` in place of the SDK's `Runner`: one Dory workflow a request, his Dory settings | `mini_dory_agent1_history.py`, `dory_open_loop.py` |
| `dory-c2` | `dory` with views and handles: the tools' results declared (`@observed`), `inspect`, and a mock of its own (`mock_llm_observed.py`) | none |

Every method's tools return their whole results: the stock quantities, the
new order's ID and the stock left (his tools gave the model stock levels and
left the order's ID and the stock left out). What the model reads is reduced
only by `dory-c2`'s views and handles, so `dory` and `dory-c2` differ in that
alone. `dory-c2`'s tools run the same SQL; its mock makes his mock's
decisions and reads only what it asks for in `observe`: the latest
order's warehouse, each line's item and quantity, whether an item exists,
whether a warehouse has 50 or more and 20 or more of it, the new order's
status. It passes the latest order's ID and the new order's on unread as
handles (`bind`), and its reply names the new order as `{{order_id_<step>}}`,
which Dory fills in with the ID of the order that commits. The summary counts
the replies that name the committed order (`replies_with_the_order_id`).

The prompts, the six tools' names and SQL, the customers drawn (same seeds
and Zipf weights), the model and the summary's fields are his; the
descriptions of `find_alternative_warehouses` and `place_new_order` say what
they return now.
One program and one prompt serve all three methods; his three scripts had a
prompt and tool results of their own. The summary adds model calls, tool calls,
runs of the run loop and, for the Dory methods, validates, conflicts,
deviations and repairs.

## Run

From `agent-tpcc/`, with the TPC-C database of go-tpc (20 warehouses, as
`reset_tpcc.sh` loads it) and the packages of `requirements.txt` plus numpy:

```bash
export PYTHONPATH=../dory-openai-agents:../dory-core:../toolspec
export TPCC_DATABASE_URL=postgresql+psycopg:///tpcc       # default; PG* variables as for psql

# one run, closed loop, his mock model (3 s a call)
MOCK_LLM=1 MOCK_LLM_DELAY=3 python openai_agents/tpcc_agents.py --method dory \
    --k 3 --concurrency 20 --skewness 1.2 --out summary.json --records records.jsonl

# open loop: --arrival-rate R --duration S [--max-inflight N --seed 42]

# his interference experiment (benchmark_agent_oltp1.sh): go-tpc beside the agent,
# 20 threads x 3 requests, go-tpc 8 threads for 120 s, skewness 0, 1.2, 1.5 and 2.0
MOCK_LLM=1 sh openai_agents/run_interference.sh
```

A real model: `OPENAI_MODEL`, `OPENAI_BASE_URL` and `OPENROUTER_API_KEY`, as for
his scripts. `run_interference.sh` takes its settings from the environment
(`K`, `AGENT_THREADS`, `GO_TPC_THREADS`, `GO_TPC_TIME`, `REPEATS`, `SKEWNESSES`,
`METHODS`, `RESET=1` to reload the database before every run) and writes
each run's summary, records and logs into `openai_agents/results/`.
`TPCC_EARLY_VALIDATION=off|observe|repair` sets their `early_validation` in
place of the loop's own (off in the closed loop, repair in the open loop, as
in his two scripts): with repair, a check between two model calls that finds
a Data call's result changed ends the run and repair starts from that call at
once, before any later model call and without a validate. Both loops set
`skip_read_only`.

## Open loop and the cross

`run_open_loop.sh` is his open-loop experiment (`../quick_oltp_simple.sh`
with his three `*_open_loop.py`): go-tpc (4 threads, closed loop) beside the
agent's requests sent at a fixed rate, then the drain; his settings are its
defaults, and `summarize_open_loop.py` counts go-tpc's transactions in the
agent's window. `dbos_dory_mock.py` runs his Dory agent on DBOS with his
mock model (`run_interference.sh`'s method `dory-dbos`).

The cross runs both loads open loop at fixed rates, after task 8's cross of
five points: go-tpc's transactions through `go-tpc-open/` (go-tpc with
`--arrival-rate`, a patch and `build.sh`) and the agent's requests through
`tpcc_agents.py --arrival-rate`, each request with `--deadline` seconds from
its arrival. `cross.py` makes a template database once and the run database
from it before every run (`synchronous_commit` off on it), runs each load
alone (`oltp`, `agents`) and the points (`point AGENT_RATE OLTP_RATE`: both
loads for 5 minutes, no warm-up), and after each point checks TPC-C's
consistency conditions 2 to 4 and the stock counters. `plot_cross.py OUT`
draws the figures into `OUT/figures`, each load alone among them: the points
are the A-line at the centre's agent rate across the OLTP rates and the T-line
at the centre's OLTP rate across the agent rates (`--agents`, requests a
minute, default 6,15,30; `--oltp`, default 200,500,800,1100,1400; `--centre`,
by default the middle of each; `--figures` names the directory). The agent's
rates are given per second or as `N/min` on the command line and per minute in
the tables and figures.

Two more lines run on SQL Server: `long-2pl` and `long-occ`, the `postgres`
method (the whole request one SERIALIZABLE transaction) on disk-based tables
(two-phase locking) and on memory-optimized tables (optimistic, read through
views `WITH (SERIALIZABLE)`). go-tpc runs there too (`-d mssql`,
`go-tpc-open/README.md`), also SERIALIZABLE, so both loads run under the
line's protocol: on the disk-based tables `--isolation 6` (`FOR UPDATE` an
update lock), on the memory-optimized tables through the same views as the
agent; it retries a transaction that lost a conflict up to 3 times. On
PostgreSQL go-tpc runs so too since 2026-12-23 (`--isolation 6`, up to 3
retries); the results from before had it at PostgreSQL's default, READ
COMMITTED, without retries.
`CROSS_MSSQL_URL` is the server's SQLAlchemy URL, `MSSQL_DB_CONTAINER` its
container; each kind has a template of its own, restored from a backup before
each run.

```bash
python openai_agents/cross.py template
python openai_agents/cross.py point 0.25 800        # 15 requests a minute beside 800 transactions a second
python openai_agents/cross.py agents dory-c2 2/min 4/min 6/min   # the agent alone at 2, 4 and 6 a minute
python openai_agents/cross.py summarize OUT && python openai_agents/plot_cross.py OUT
python openai_agents/plot_cross.py OUT --agents 2,4,6 --figures figures-a4   # the cross centred on 4 a minute
python openai_agents/cross.py template --database 2pl && python openai_agents/cross.py template --database occ
python openai_agents/cross.py point 4/min 1200 long-2pl long-occ
python openai_agents/plot_cross.py OUT --agents 1,2,3,4,5,6 --oltp 200,400,600,800,1000,1200,1400 --centre 4,1200
python openai_agents/plot_cross.py ALONE OUT --database 2pl --lines long-2pl --agents 2,4,6 --oltp 100,150,200,250,300
```

## Results

The final report's runs are in `../../final-report/data`. The sets below are
from before it and are in the repository's history: `git checkout d7698f7 --
agent-tpcc/openai_agents/results/<name>` brings one back.

Five runs of the interference experiment (his settings, his mock model at 3 s a call; each directory's `config.json`
says how it ran and `run.sh` runs it again) have each run's summary and records,
and `summary.csv` and `gotpc.jsonl`, which `summarize_interference.py` wrote
from the summaries and go-tpc's logs; the logs are not kept.

| directory | methods | Dory |
|---|---|---|
| `interference-mock3-20261214T113223Z` | postgres, nocc, dory | before a2e4940 |
| `interference-mock3-c2-20261214T130257Z` | dory-c2 | before a2e4940 |
| `interference-mock3-effects-20261214T144320Z` | dory, dory-c2 | a2e4940, reverted since: outside V only the db steps that changed rows or bound handles were re-executed |
| `interference-mock3-default-20261215T122544Z` | dory, dory-c2 | Dory as it is: outside V every earlier db step is re-executed |
| `interference-mock3-early-20261215T141836Z` | dory, dory-c2 | as the one above, with `early_validation` repair (`TPCC_EARLY_VALIDATION=repair`) |

Mean latency in seconds at skewness 0, 1.2, 1.5 and 2.0 (every request
succeeded but postgres's 20, 18, 17 and 11 of 60): nocc 15.9, 15.9, 15.8,
15.8; postgres 43.0, 46.9, 48.9, 52.5; dory 22.7, 23.3, 25.9, 64.3 (50.6,
46.5, 49.6, 87.9 before a2e4940); dory-c2 25.9, 35.2, 41.7, 29.7 (52.2,
50.8, 56.4, 92.8 before). In these runs the tools of postgres, nocc and
dory still gave the model his reduced results (stock levels, the NewOrder
without its order ID and the stock left); dory-c2's were whole as now.
With Dory as it is and whole results in every method (the fourth set): dory
55.7, 58.4, 70.6, 106.4 with 6.6, 7.3, 8.7 and 15.2 model calls a request;
dory-c2 53.8, 53.4, 63.5, 91.1 with 5.5, 5.5, 6.0 and 9.1. With early
validation on top (the last set): dory 55.4, 58.4, 70.5, 104.8 with 5.8,
6.5, 8.3 and 13.8 model calls and 86, 144, 109 and 110 early repairs;
dory-c2 53.0, 53.1, 55.9, 80.5 with 5.2, 5.4, 5.8 and 8.3, and 15, 14, 27
and 75 early repairs.

His open loop (`open-loop-mock3-20261215T170606Z`: his settings, 60
requests a minute for 120 s at skewness 0, mock model at 3 s a call;
`open-loop-smoke-20261215T160009Z`: 120 a minute for 50 s): nocc completes
every request in 15.2 s; postgres, dory and dory-c2 almost none (dory-c2 4
of 120), go-tpc's 4 threads changing the district rows the whole time.

The cross (`cross-20261216T054136Z`, with `run.sh`; each load alone at the
calibration's rates in `cross-alone-20261216T034705Z`; the `aborted-` sets
are runs stopped early, kept as they are): skewness 1.5, a 100 s deadline,
5 minutes a point. Requests placed a minute in the window, the A-line at 15
a minute beside 200, 500, 800, 1100 and 1400 transactions a second: nocc
14.4 at every point; postgres 0 at every point (its long transaction meets
40001 at the district row and fails after 3 retries); dory 8.2, 0.2, 0, 0,
0 (the order's ID changes, so the model is called again); dory-c2 14.2,
14.0, 14.2, 12.8, 8.4. The T-line at 800 a second with 6, 15 and 30 a
minute: nocc 5.8, 14.4, 28.6; postgres 0; dory 0.2, 0, 0.2; dory-c2 5.8,
14.2, 6.2. go-tpc does every transaction at 800 a second beside every
method; alone it keeps up to 1400 (28.5 ms on average there), and in the
cross at 1400 each method left some unfinished (464 to 2255). Each
consistency check passed. Alone, every method keeps up at 6 a minute, and
all but postgres at 15.

## Test

```bash
PYTHONPATH=../dory-openai-agents:../dory-core:../toolspec python -m pytest -q openai_agents/tests
```

No database: the customers drawn are checked against those of his runs in
`logs/`, and his mock model drives the agent to its order through the SDK's
`Runner` and through the postgres method, with the tools' SQL replaced by
fakes, and the model gets the tools' whole results; `dory-c2`'s mock places
the same order through the SDK's `Runner` with toolspec's request
environment for the handles.
