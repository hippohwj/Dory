# Final report: Section 7 rerun

The final, valid result sets of the Section 7 rerun, the figures and tables made from them, and how to run each
experiment again. Every experiment runs on the OpenAI Agents SDK (`dory-openai-agents/`, `dory-core/`,
`toolspec/`). Every model call is the LLM replay: a real GPT-4o call (gpt-4o-2024-11-20) of the same kind, its
answer with the request's values put in and its latency (`tau-bench/src/premise_bench/replay_model.py`; task 8
replays 500 recorded calls, TPC-C 1,011). E5 gives every call a fixed delay d instead, and E6 uses the replay's
latencies only.

## Experiments

| Experiment | Figure / table | Run from | Command |
| --- | --- | --- | --- |
| Calibration of the LLM replay | - | `tau-bench/` | `results/eval-calibration-run.sh task8\|tpcc-raw\|tpcc-c2 CAP` (real model calls, at most CAP), then `results/eval-calibration-run.sh build` and `build-history-from-task8` |
| E1, concurrent agents, task 8 | Figure 6, Table 3 | `tau-bench/` | `results/eval-task8-run.sh SET e1-rate-R` (R = 2, 4, 8, 16, 32, 64, 128), then `results/eval-task8-run.sh SET e1-skew-64` for (c)(d) (h = 0.9 is `e1-rate-64`'s run); `e1-wide-64` and `e1-wide-128` for the long transactions' points with more than 48 requests in flight; `METHODS="plain dory-c2 long-ssi" results/eval-task8-run.sh pg e1-high-256` and `results/eval-task8-run.sh SET e1-high-256` on `2pl` and `occ` for 256 a minute, which the figures leave out (1,024 request fixtures, up to 256 requests in flight; PostgreSQL's `max_connections` 600 or more) |
| E1, Dory on each database | Dory backends (`backends.pdf`) | `tau-bench/` | `results/eval-task8-run.sh SET e1-dory-R` (R = 2 to 128, and 256, not drawn; SET `2pl` and `occ`; on `pg` they are E1's runs) |
| E3, concurrent agents, TPC-C | Figure 6 (TPC-C), Table 3 (TPC-C) | `agent-tpcc/` | `openai_agents/eval_run.sh SET e3` for (a)(b) (2 to 128 a minute, and 256, not drawn); `SKEWNESS=S E3_RATES="64/min" openai_agents/eval_run.sh SET e3` (S = 0.5, 1, 2, 2.5; 1.5 is (a)(b)'s run) for (c)(d); once before, `CROSS_WAREHOUSES=1 python openai_agents/cross.py template --database SET` |
| E5, inference latency | Figure 7a | `tau-bench/` | `results/eval-task8-run.sh SET e5` |
| E6, task complexity | Figure 7c | `tau-bench/` | `results/eval-task8-run.sh SET e6` |
| E7, ablation | Figure 8 | `tau-bench/` | `results/eval-ablation-run.sh sweep` (PostgreSQL; `smoke` first, 8 short runs that check a machine); drawn with `python tau-bench/plots/task8/plot_eval_ablation.py --runs final-report/data/eval-ablation-pg --out-dir final-report/figures` from the repository root |
| E8, hybrid, task 8 | Figure 9 | `tau-bench/` | `results/eval-task8-run.sh SET e8-P` (P = A1, A2, A3, T1, T3), `e8-agents-R` (R = 2, 4, 6), `e8-oltp`; Dory (2PL): `METHODS=dory-c2 OUT=results/eval-e8-2pl-dory results/eval-task8-run.sh 2pl e8-P` and `METHODS=dory-c2 OUT=results/eval-e8-agents-2pl-dory results/eval-task8-run.sh 2pl e8-agents-R` |
| E10, hybrid, TPC-C | Figure 9 (TPC-C) | `agent-tpcc/` | `openai_agents/eval_run.sh SET e10-P` (P = A1, A2, A3, T1, T3), `e10-agents`, `e10-oltp` |
| Figures and tables | Figures 6, 7, 9; Table 3 | repository root | `python tau-bench/plots/task8/plot_eval_section7.py --results final-report/data --out-dir final-report/figures` |

SET is `pg` (PostgreSQL: Plain, Long-SSI, Dory), `2pl` (SQL Server, disk-based tables with the hot rows read
under update locks: Long-2PL) or `occ` (SQL Server, memory-optimized tables: Long-OCC, Long-OCC + Cache). Dory
is dory-c2 (views and handles) with early validation (repair). Each run script's header gives the settings of
every point and the environment it needs. One client process sends a point's requests. The TPC-C requests'
districts and customers follow a Zipf distribution of skewness 1.5 (`SKEWNESS`, the run script's default);
task 8's requests book one hot date with probability h (0.9 in E1, E5 and E6, 0.8 in E8).

## Layout

- `data/`: one directory a result set, as the run scripts write them (result data only: no `runs/`, no logs),
  and beside each its `.environment.json` (the machine, the database container's limits). Paths inside the
  result files are relative to the repository's root; the per-call traces (`model_calls.jsonl`) are not in git.
  - `eval-e1-rate-<set>`: E1, Figure 6 (a)(b), task 8, and Table 3; `eval-e1-skew-64-<set>`: its (c)(d), at 64
    requests a minute (h = 0.9 from `eval-e1-rate-<set>`); `eval-e1-skew-<set>`: the same at 32 a minute, not
    drawn; `eval-e1-wide-<set>`: the long transactions' points at 64 and 128 a minute again with up to 256
    requests in flight, drawn in place of `eval-e1-rate-*`'s and `eval-e1-skew-64-*`'s; `eval-e1-dory-<set>`:
    Dory on SQL Server, the Dory backends figure; `eval-e1-high-<set>` and `eval-e1-dory-high-<set>`: both at
    256 a minute, not drawn.
  - `eval-e3-s<S>-<set>-r1`: E3, Figure 6's TPC-C version: S = 1.5 (a)(b) and Table 3 (TPC-C), the other
    skewnesses (c)(d), at 64 a minute (not drawn: S = 1.5 at 256 a minute, and the baselines at 128 with
    S = 2 and 2.5).
  - `eval-e5-<set>`, `eval-e6-<set>`: E5 and E6, Figure 7.
  - `eval-ablation-pg`: E7, Figure 8 (its three control runs, in `summary.md`, are not drawn).
  - `eval-e8-<set>`, `eval-e8-agents-<set>`, `eval-e8-oltp-<set>`: E8, Figure 9, task 8, and each load
    alone; `eval-e8-2pl-dory` and `eval-e8-agents-2pl-dory`: Dory (2PL).
  - `eval-e10-s1.5-<set>-r1`, `eval-e10-agents-s1.5-<set>-r1`, `eval-e10-oltp-<set>-r1`: E10, Figure 9's
    TPC-C version, and each load alone (go-tpc's OLTP load is not skewed, so its sets have no skewness).
  - `superseded-*`: sets replaced by a later run, kept as they were: `superseded-skew0-*`, TPC-C at skewness 0;
    `superseded-3retries-*`, TPC-C where the long transactions gave up after three retries;
    `superseded-fourclients-*`, points whose requests four client processes sent;
    `superseded-beside-tpcc-*`, Dory on SQL Server at 256 a minute while TPC-C runs used the same machine;
    `superseded-jit-*`, Dory on TPC-C while PostgreSQL compiled its commit guard's statement
    (`agent-tpcc/openai_agents/cross.py`, `Postgres`).
  - `<set>`: `pg`, `2pl` or `occ`, as above.
- `RUN_RECORDS.md`: each experiment's run record (date, command, model, hardware and its limits, databases,
  parameters, raw results, deliverables) and where the runs differ from the plan.
- `machine-comparison/`: the A/B runs that compared the two test machines before the formal runs.
- `figures/`: the figures (PDF, PNG), the CSVs behind them and the LaTeX tables, made by the plot script, and
  `captions.tex`, the LaTeX of each figure (caption, label, Figure 9's panel captions). `superseded-*` there are
  figures no longer used: TPC-C at skewness 0, and E3 by the number of warehouses.

The CSVs give every point of E1 and E3 the plan's cost metrics too: success rate, P99 latency, and model calls,
tokens and dollars per succeeded task (all of the point's calls over its succeeded tasks; the tokens are those of
the real calls replayed; GPT-4o's list price of 2026-12-19, $2.50, $1.25 cached and $10 a million input, cached
input and output tokens).

The TPC-C summaries made before 2026-12-20 12:10 UTC named the client's model, `mock-tpcc` (the mock answers to any
name), and their config lines the mock's 3 s a call, which the LLM replay does not use. In this copy their
`"model"` says what answered the calls, `llm-replay:gpt-4o-2024-11-20`, and `"model_seconds"` is null; nothing
else was changed. Later runs record it so themselves.

## Code

| Path | What |
| --- | --- |
| `dory-core/` | Dory's runtime (`dory` package) |
| `dory-openai-agents/` | Dory's adapter for the OpenAI Agents SDK (`DoryRunner`, `@db_step`) |
| `toolspec/` | Tools as data; views and handles (`Observed`) |
| `tau-bench/src/premise_bench/task8_openai_agents.py` | Task 8 as an SDK agent: Plain, the long transaction (Long-SSI, Long-2PL, Long-OCC by database), Long-OCC + Cache, Dory |
| `tau-bench/src/premise_bench/replay_model.py` | The LLM replay |
| `tau-bench/src/premise_bench/sampled_model.py` | The calibration's records and the latency draws |
| `tau-bench/src/premise_bench/task8_eval_compare.py` | E1 and E8's runner (open loop) |
| `tau-bench/src/premise_bench/task8_openai_agents_compare.py` | E5's runner |
| `tau-bench/src/premise_bench/task8_openai_agents_history*.py` | E6: task 8 with K earlier reservations |
| `tau-bench/src/premise_bench/task8_openai_agents_ablation*.py`, `tau-bench/results/eval-ablation-run.sh`, `tau-bench/plots/task8/plot_eval_ablation.py` | E7: the lines of the ablation, its runner, run script and figure |
| `tau-bench/src/premise_bench/task8_hybrid_ol*.py` | The open-loop OLTP transactions beside the agents (E8) |
| `tau-bench/results/eval-task8-run.sh`, `eval-calibration-run.sh` | The task 8 experiments' and the calibration's run scripts |
| `agent-tpcc/openai_agents/tpcc_agents.py` | The TPC-C agent on the SDK: Plain, Long-SSI, Long-2PL, Long-OCC, Long-OCC + Cache, Dory |
| `agent-tpcc/openai_agents/cross.py` | E3 and E10's runner: the agent and go-tpc's transactions at fixed rates |
| `agent-tpcc/openai_agents/go-tpc-open/` | The open-loop patches of go-tpc |
| `agent-tpcc/openai_agents/eval_run.sh` | The TPC-C experiments' run script |
| `tau-bench/plots/task8/plot_eval_section7.py` | Figures 6, 7 and 9 and Table 3 from the result sets |
