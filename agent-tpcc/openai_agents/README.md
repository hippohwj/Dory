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

`dory-c2`'s tools run the same SQL and return their whole results (the stock
quantities, the new order's ID and the stock left too); its mock makes his
mock's decisions and reads only what it asks for in `observe`: the latest
order's warehouse, each line's item and quantity, whether an item exists,
whether a warehouse has 50 or more and 20 or more of it, the new order's
status. It passes the latest order's ID and the new order's on unread as
handles (`bind`), and its reply names the new order as `{{order_id_<step>}}`,
which Dory fills in with the ID of the order that commits. The summary counts
the replies that name the committed order (`replies_with_the_order_id`).

The prompts, the six tools (names, descriptions, SQL), the customers drawn
(same seeds and Zipf weights), the model and the summary's fields are his.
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

## Results

`results/` keeps the result data of three runs of the interference experiment
(his settings, his mock model at 3 s a call; each directory's `config.json`
says how it ran and `run.sh` runs it again): each run's summary and records,
and `summary.csv` and `gotpc.jsonl`, which `summarize_interference.py` wrote
from the summaries and go-tpc's logs; the logs are not kept.

| directory | methods | Dory |
|---|---|---|
| `interference-mock3-20261214T113223Z` | postgres, nocc, dory | before a2e4940 |
| `interference-mock3-c2-20261214T130257Z` | dory-c2 | before a2e4940 |
| `interference-mock3-effects-20261214T144320Z` | dory, dory-c2 | a2e4940: outside V only the db steps that changed rows or bound handles are re-executed |

Mean latency in seconds at skewness 0, 1.2, 1.5 and 2.0 (every request
succeeded but postgres's 20, 18, 17 and 11 of 60): nocc 15.9, 15.9, 15.8,
15.8; postgres 43.0, 46.9, 48.9, 52.5; dory 22.7, 23.3, 25.9, 64.3 (50.6,
46.5, 49.6, 87.9 before a2e4940); dory-c2 25.9, 35.2, 41.7, 29.7 (52.2,
50.8, 56.4, 92.8 before).

## Test

```bash
PYTHONPATH=../dory-openai-agents:../dory-core:../toolspec python -m pytest -q openai_agents/tests
```

No database: the customers drawn are checked against those of his runs in
`logs/`, and his mock model drives the agent to its order through the SDK's
`Runner` and through the postgres method, with the tools' SQL replaced by
fakes; `dory-c2`'s mock places the same order through the SDK's `Runner` with
toolspec's request environment for the handles.
