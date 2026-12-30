# The LLM replay: how to use it

No experiment here calls a model. GPT-4o was called once, beforehand, and every call was recorded. In an
experiment each model call takes one of those recorded calls: its answer, with the values of the request at hand
put in, and its latency. So a run costs nothing, needs no key, and meets real answers and real latencies.

There are three steps. The first two are done: the recorded calls and the replay files built from them are in the
repository, so after a clone the experiments run on them at once (step 3).

| Step | Command | Calls a model |
| --- | --- | --- |
| 1. Record real calls | `scripts/eval-calibration-run.sh PART CAP` | yes |
| 2. Build the replay files from them | `scripts/eval-calibration-run.sh build-replay` | no |
| 3. Run the experiments on it | `scripts/eval-task8-run.sh`, `eval-tpcc-run.sh`, `eval-ablation-run.sh` | no |

All commands below run from the repository's root, in the environment of `config/environment.example.sh`.

## What happens in a call

1. The call has a class: the step of the request it is (task 8: `lookup_user`, `pick_history`, `search_params`,
   `confirm_booking`, `final_response`; TPC-C: `get_latest_order`, `get_order_lines`, `inspect_items`,
   `place_new_order`, `reply`, and the same five as `c2/...` for Dory, whose tools differ).
2. Among the class's recorded calls, those whose conversation had the same form as this one are eligible (the same
   tools called before, the same outcomes; for TPC-C, as many items, or the nearest number). One is drawn, at random,
   by (seed, request, class, n), n counting the request's earlier calls of that class. So every method draws the same
   calls for the same request, and a run can be repeated.
3. The recorded answer is returned with this request's values in the place of the recorded one's: the customer, the
   dates, the certificate, the order, its items and quantities. Which tools are called, how, and the wording stay
   GPT-4o's.
   TPC-C's calls were recorded at one warehouse. In a run on more (Figure 6 (c)(d)) the stock is asked of the two
   warehouses after the customer's, and each line is supplied by the one whose stock looked healthier; an item whose
   stock the recorded answer did not ask for is supplied by the customer's own.
4. The call takes the recorded latency.

Example, from Figure 6's runs: Plain's `request_0001` at `confirm_booking` drew the call recorded for `request_0070`.
There GPT-4o had asked to book customer_0070 and a companion, Quinn Diaz, on 2024-08-03 with certificate_0070, in
2.27 s. The agent gets the same `book_reservation` call for customer_0001 and Hugo Evans on 2024-06-01 with
certificate_0001, after 2.27 s.

A call Dory reuses, or one Long-OCC + Cache answers from its cache, draws nothing: it costs no time and no tokens. If no
recorded call is eligible, a scripted answer takes its place, with a latency of the class; this never happened in E1,
E3, E8 and E10.

E6 and E7's task 8 version take only the latency and answer with the scripted model, since a longer history or more
reasoning steps were not recorded. E5 uses no recorded calls: each call takes the fixed delay d.

## The files

| File | Experiments | Built from | Recorded calls |
| --- | --- | --- | --- |
| `tau-bench/results/eval-calibration-gpt-4o/task8-replay.json` | E1, E8 | `task8.calls.jsonl` | 500: 100 a class |
| `agent-tpcc/results/eval-calibration-gpt-4o/tpcc-replay.json` | E3, E10, E7's TPC-C version | `tpcc-raw.calls.jsonl`, `tpcc-c2.calls.jsonl` | 1,011: 100 to 105 a class |
| `tau-bench/results/eval-calibration-gpt-4o/history-from-task8.json` | E6, E7's task 8 version (latencies only) | `task8.calls.jsonl` | the same 500; each `review_history_k` has `pick_history`'s |

The model was gpt-4o-2024-11-20, at temperature 0, on 2026-12-19 (Dory's TPC-C calls on 2026-12-21). SHA-256 of the
files, the ones the runs used:

```
8e6bfaa197f8e7f5c36bf126ef2a89ad0ab2e03f2bc214861fcbf089d6f479fe task8-replay.json
618a0884f67f6bb923644f7f0894127cf572ee3030c051b26f31f38173adf1f9 history-from-task8.json
c493e52c4e700a753cb9965bc6dee369903995a4a93cd91e85352d5ac272e785 tpcc-replay.json
```

## Step 2: build the files

Only after new calls (step 1), or to check the files. From the recorded calls in the repository, in a few seconds,
with no model, key or database:

```bash
final-report/scripts/eval-calibration-run.sh build-replay
```

It writes the three files of the table above, byte for byte those the runs used. Beside each `NAME.calls.jsonl` the
build reads `NAME.exchanges.jsonl.gz` (the conversations) and the requests' outcomes (`NAME.requests.jsonl` or
`NAME.records.jsonl`); calls with an error or a retry, and those of requests that failed, are left out. The script calls
`premise_bench.replay_model build` for the first two and `premise_bench.sampled_model build` for the third. To look into
a file, and to test the replay (no database either):

```bash
cd tau-bench
PYTHONPATH=src python -m premise_bench.replay_model show results/eval-calibration-gpt-4o/task8-replay.json
PYTHONPATH=src python -m pytest -q tests/test_replay_model.py
```

## Step 3: run with the replay

The run scripts use these files by default, so nothing has to be set:

```bash
final-report/scripts/eval-task8-run.sh pg e1-rate-32        # task8-replay.json
final-report/scripts/eval-task8-run.sh pg e6                # history-from-task8.json
final-report/scripts/eval-ablation-run.sh sweep             # history-from-task8.json
final-report/scripts/eval-tpcc-run.sh pg e3                 # tpcc-replay.json
```

To use another file, give its absolute path: `CALIBRATION=FILE` before `eval-task8-run.sh` (E1, E8) and
`eval-tpcc-run.sh`, `HISTORY_CALIBRATION=FILE` before `eval-task8-run.sh SET e6` and `eval-ablation-run.sh`. The scripts
pass it to the runners as `--sampled-latency FILE`. The file's own format decides what is taken from it: a file built
by `replay_model` gives answers and latencies, one built by `sampled_model` (`task8.json`, `tpcc.json`,
`history-from-task8.json`) latencies only.

How to see it in the results:

- Task 8: a request's `model_usage` in `requests.jsonl` has `sampled_seconds`, the sum of the latencies it drew. `llm`
  and `llm_model` say `fake` and `task8-fake`: the scripted model that runs beside the replay, not a real one.
- TPC-C: `model` in a run's summary is `llm-replay:gpt-4o-2024-11-20`, and `sampled_latency` in `agents.jsonl` has the
  file and its SHA-256.
- Each call's `replay` names the recorded call it took (file, line, request), or says `scripted`: in TPC-C's
  `*.records.jsonl` under `calls`, and in the `model_calls.jsonl` that a task 8 run writes (not kept here).
- Tokens and dollars are the recorded calls', at GPT-4o's list price. Nothing was billed.

## Step 1: record new calls

Only for another model, or after a change to the agents' prompts or tools: a replay file fits the conversations it was
recorded from. This step calls the model and costs money. The recording used here made 1,512 calls, $10.58 at GPT-4o's
list price ($0.63 at GPT-4o mini's).

```bash
export TASK8_LLM_MODEL=<model> TASK8_LLM_BASE_URL=<an OpenAI-compatible URL> TASK8_LLM_API_KEY=<key>
export OUT=/absolute/path/new/task8 TPCC_OUT=/absolute/path/new/tpcc     # else it writes over the recorded calls
final-report/scripts/eval-calibration-run.sh check 30          # 30 calls: does the model answer as expected?
final-report/scripts/eval-calibration-run.sh task8 520         # 10 x 10 requests, about 500 calls each
final-report/scripts/eval-calibration-run.sh tpcc-raw 520
final-report/scripts/eval-calibration-run.sh tpcc-c2 550
final-report/scripts/eval-calibration-run.sh build
final-report/scripts/eval-calibration-run.sh build-replay
```

The number is a hard limit on the calls, retries included. The requests run without contention, on PostgreSQL (task 8's
database and TPC-C's one-warehouse template, `config/databases.md`). `build` puts the calls in `$OUT` and `$TPCC_OUT`,
and `build-replay` the replay files beside them; give those to the run scripts with `CALIBRATION` and
`HISTORY_CALIBRATION` (step 3). Dollars are computed at GPT-4o's price whatever the model. The key and the URL are
written to no file.

## Code

`tau-bench/src/premise_bench/replay_model.py` (drawing, putting the values in, building; its header has the exact
rules) and `sampled_model.py` (latencies only, recording, the limit on calls). `task8_openai_agents.py` and
`agent-tpcc/openai_agents/tpcc_agents.py` use them.
