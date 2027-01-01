# Final report: Section 7 rerun

The final results of the Section 7 rerun, with the scripts and the configuration that made them. Every experiment
runs on the OpenAI Agents SDK. Six runs called the real GPT-4o (`eval-real-32-*`, one point of Figure 6). In all the
others every model call is the LLM replay, a recorded GPT-4o call (gpt-4o-2024-11-20) of the same kind, its answer with
the request's values put in and its latency (E5 gives every call a fixed delay d instead, and E6 and E7's task 8 version
use the recorded latencies only).

| Directory | What |
| --- | --- |
| `figures/` | The figures (PDF, PNG), the numbers behind them (CSV), the LaTeX tables, and `captions.tex` |
| `data/` | The result sets the figures and tables use, one directory for each, named as its command names it (next section), as the run scripts wrote them but without the runs that nothing uses (`config.json` and `config.jsonl` still name their points), and beside each its `.environment.json` (the machine, the database container's limits). No logs. A point's runs are all in its set: in TPC-C one made again with the same seed is `<run>-again<N>` |
| `config/` | `runs.csv`: the settings of each of the 856 runs and the figure it is in; `databases.md`: the servers; `environment.example.sh`: the variables the scripts read; `requirements.txt`: package versions |
| `scripts/` | The run scripts, the plot scripts and `list_runs.py`, which writes `config/runs.csv` |
| `LLM_REPLAY.md` | How the LLM replay works and how to use it: run with it, build its files, record new calls |
| `RUN_RECORDS.md` | A table an experiment: date, command, machine, databases, parameters, results; and where the runs differ from the plan |

## Commands and raw results

Each command with the directory in `data/` that has our runs of it. A command gives its own directory the same name, in
`tau-bench/results/` (`eval-task8-run.sh`, `eval-ablation-run.sh`) or `agent-tpcc/results/` (`eval-tpcc-run.sh`). The scripts are in
`scripts/`; [Experiment Reproduction](../EXPERIMENT_REPRODUCTION.md) has the same commands as blocks to copy, after what has to be set.
Capital letters stand for the values given with a command; in a directory's name they are the same values.

SET is `pg` (PostgreSQL: Plain, Long-SSI, Dory), `2pl` (SQL Server, disk-based tables with the hot rows read under
update locks: Long-2PL) or `occ` (SQL Server, memory-optimized tables: Long-OCC, Long-OCC + Cache). Dory is dory-c2
(views and handles) with early validation (repair), in Figure 8's task 8 version dory-c2a (views only: the model sees the fare). A request's deadline is in `config/runs.csv` for
each run: 300 s in E7's task 8 version, the seven-point TPC-C sets and the points of Figures 6 and 8 where a request could take 100 s, 5400 s
in E5 and E6, and 100 s in the others.

| Experiment | Command | Raw results in `data/` |
| --- | --- | --- |
| **E1, concurrent bookings** | `DEADLINE=300 TASK8_MAX_WORKERS=256 eval-task8-run.sh SET e1-rate-R`, R = 4, 8, 16, 32, 64, 128 | `eval-e1-rate-SET` |
|  | `DEADLINE=300 TASK8_MAX_WORKERS=256 eval-task8-run.sh SET e1-skew-64` | `eval-e1-skew-64-SET`; h = 0.9 is `e1-rate-64`'s |
| One point on the real GPT-4o | `METHODS=M eval-task8-run.sh SET real-32`, M = plain, long-ssi, dory-c2 on pg, long-ssi on 2pl, long-ssi, long-cache on occ; the model's name, address and key and the most calls it may make are in the environment (the script's header) | `eval-real-32-SET-M` |
| **E3, concurrent replenishment** | `RETRIES=task8 DEADLINE=300 OUT=results/eval-e3-s1.5-SET-r1 eval-tpcc-run.sh SET e3` | `eval-e3-s1.5-SET-r1` |
|  | `RETRIES=task8 SKEWNESS=S DEADLINE=300 OUT=results/eval-e3-w8-sS-SET-r1 eval-tpcc-run.sh SET e3-w8`, S = 0, 0.5, 1, 1.5, 2, 2.5 | `eval-e3-w8-sS-SET-r1` |
| **E4, correctness** | in `tau-bench/`: `python -m premise_bench.task8_correctness_compare run --config main,o0,o0.25,o0.5,o0.75,disjoint,serial,agents-only,retime-only --output my-results/task8-correctness-w16-d1` | not in `data/`: `tau-bench/results/task8-correctness-w16-d1` |
| **E5, LLM latency** | `eval-task8-run.sh SET e5` | `eval-e5-SET` |
| **E6, task complexity** | `eval-task8-run.sh SET e6` | `eval-e6-SET` |
| **E7, ablation, task 8** | `eval-ablation-run.sh sweep --lines ssi,base,repair,pushdown,early --arrivals-per-min 5` | `eval-ablation-pg` |
| **E7, ablation, TPC-C** | `SKEWNESS=S REP=N DEADLINE=300 eval-tpcc-run.sh pg ablation`, S = 1, 1.5, 2, 2.5; N = 1, 2, 3 | `eval-ablation-tpcc-sS-pg-rN`; of its five lines (`BARS`) ours has Long-SSI (`ssi`) for N = 1 only. 18 of the other runs were made without `DEADLINE`; no request in them took 100 s |
| **E8, hybrid, task 8**, seven points a line | `eval-task8-run.sh SET e8-seven-60-O`, O = 1, 500, 1000, 1500, 2000, 2500, 3000; `eval-task8-run.sh SET e8-seven-R-1500`, R = 1, 20, 40, 60, 80, 100, 120 | `eval-e8-seven-SET` |
| lower rates | `eval-task8-run.sh SET e8-P`, P = A1, A2, A3, T1, T3, T4, T5, T6 | `eval-e8-SET` |
| 32 and 64 tasks/min | `eval-task8-run.sh SET e8-P`, P = T7, T8; SET = pg, 2pl | `eval-e8-high-SET` |
| the agents alone | `eval-task8-run.sh SET e8-agents-R`, R = 2, 4, 6 | `eval-e8-agents-SET` |
|  | `eval-task8-run.sh SET e8-agents-R`, R = 16, 32, 64, 128 | `eval-e8-agents-limit-SET` |
| the OLTP load alone | `eval-task8-run.sh SET e8-oltp` | `eval-e8-oltp-SET` |
|  | `eval-task8-run.sh SET e8-oltp-limit` | `eval-e8-oltp-limit-SET` |
| **E10, hybrid, TPC-C**, seven points a line | `DEADLINE=300 eval-tpcc-run.sh SET e10-seven-45-O`, O = 1, 100, 200, 300, 400, 500, 600; `DEADLINE=300 eval-tpcc-run.sh SET e10-seven-R-300`, R = 1, 15, 30, 45, 60, 75, 90 | `eval-e10-seven-s1.5-SET-r1` |
| lower rates | `eval-tpcc-run.sh SET e10-P`, P = A1, A2, A3, T1, T3, T4, T5, T6 | `eval-e10-s1.5-SET-r1` |
| 32 and 64 tasks/min | `eval-tpcc-run.sh SET e10-P`, P = T7, T8; SET = pg, 2pl | `eval-e10-high-s1.5-SET-r1` |
| the agents alone | `eval-tpcc-run.sh SET e10-agents` | `eval-e10-agents-s1.5-SET-r1` |
| the OLTP load alone | `eval-tpcc-run.sh SET e10-oltp` | `eval-e10-oltp-SET-r1` |
|  | `eval-tpcc-run.sh SET e10-oltp-limit` | `eval-e10-oltp-limit-SET-r1` |
| the agents' skewness, Long-2PL | `SKEWNESS=S OUT=results/eval-e10-sS-2pl-r1 eval-tpcc-run.sh 2pl e10-A2`, S = 0, 2.5 | `eval-e10-sS-2pl-r1` |
| **Dory on 2PL and OCC**, E1 | `eval-task8-run.sh SET e1-dory-R`, R = 2, 4, 8, 16, 32, 64, 128; SET = 2pl, occ | `eval-e1-dory-SET` |
|  | `eval-task8-run.sh SET e1-dory-h1`; SET = 2pl, occ | `eval-e1-dory-h1-SET` |
| E3 | `METHODS=dory-SET DEADLINE=300 OUT=results/eval-e3-s1.5-SET-dory-r1 eval-tpcc-run.sh SET e3`; SET = 2pl, occ | `eval-e3-s1.5-SET-dory-r1` |
| E8, seven points a line | `METHODS=dory-c2 OUT=results/eval-e8-seven-2pl-dory eval-task8-run.sh 2pl e8-seven-R-O`, R-O as above | `eval-e8-seven-2pl-dory` |
| E8, lower rates | `METHODS=dory-c2 OUT=results/eval-e8-2pl-dory eval-task8-run.sh 2pl e8-P`, P = A1, A2, A3, T1, T3, T4, T5, T6 | `eval-e8-2pl-dory` |
| E8, 32 and 64 tasks/min | `METHODS=dory-c2 OUT=results/eval-e8-high-2pl-dory eval-task8-run.sh 2pl e8-P`, P = T7, T8 | `eval-e8-high-2pl-dory` |
| E8, the agents alone | `METHODS=dory-c2 OUT=results/eval-e8-agents-2pl-dory eval-task8-run.sh 2pl e8-agents-R`, R = 2, 4, 6 | `eval-e8-agents-2pl-dory` |
| E10, lower rates | `METHODS=dory-2pl OUT=results/eval-e10-s1.5-2pl-dory-r1 eval-tpcc-run.sh 2pl e10-P`, P = A1, A2, A3, T1, T3, T4, T5, T6 | `eval-e10-s1.5-2pl-dory-r1` |
|  | `METHODS=dory-occ OUT=results/eval-e10-s1.5-occ-dory-r1 eval-tpcc-run.sh occ e10-P`, P = A1, A2, A3 | `eval-e10-s1.5-occ-dory-r1` |
| E10, 32 and 64 tasks/min | `METHODS=dory-2pl OUT=results/eval-e10-high-s1.5-2pl-dory-r1 eval-tpcc-run.sh 2pl e10-P`, P = T7, T8 | `eval-e10-high-s1.5-2pl-dory-r1` |

In Figure 6 a request's deadline is 300 s. The points where no request took 100 s were run with a 100 s deadline, which
changes nothing in their results; every point where one did was run again with 300 s, by one method at a time, and
its runs took the place of the earlier ones in the set (those are in the history). The commands above give every point
300 s at once; ours were:

- Task 8, with up to 256 requests in flight: `METHODS=M POLICIES=hotspot:H DEADLINE=300 TASK8_MAX_WORKERS=256
  eval-task8-run.sh SET P`, P = `e1-rate-R` up to 32 a minute, `e1-wide-64` or `e1-wide-128`. Long-2PL's and Long-OCC's
  point at 64 a minute and h = 0.9 has three runs each with the same seed; the figure has their mean.
- TPC-C: `METHODS=M SKEWNESS=1.5 DEADLINE=300 E3_RATES=R/min eval-tpcc-run.sh SET e3` and `METHODS=M SKEWNESS=S
  DEADLINE=300 E3_W_RATE=64/min eval-tpcc-run.sh SET e3-w8`. Every point of Long-OCC + Cache has 300 s: it has Dory's views and
  handles in Figure 6 and in the seven-point figure, and the plain tools in Figure 9 with eight points.
- TPC-C's long transactions, with `RETRIES=task8` and an `OUT` in the same two commands: before a request is tried again
  they wait as task 8's do, 1 ms and then 1.5 times longer each time, up to 2 s, and only the deadline cuts an attempt.
  The points made without it are those in which no request was tried again (4 requests a minute, and Long-2PL's at 8 a
  minute and at s = 0 and 0.5). Long-2PL's points at 64 and 128 a minute and from s = 1 on have three runs each with the
  same seed; the figure has the one with the fewest model calls a completed request, and its bars go from the least to the
  most of the three. Long-2PL's point at 32 a minute, in Table 3 too, is one run with `TPCC_UPDATE_LOCKS=1`: the long
  transaction takes the update lock on its district's row before its first read, not at the order. In Figures 8 and 9 TPC-C's long transactions wait 1 s, twice as long each time, up to
  8 s, and an attempt is cut at 180 s.

A run script leaves out a point that its set has already, so a run made again, or a point with another deadline, had an
`OUT` of its own and was put into the set afterwards. `config.json` of such a task 8 set lists under `other_runs` what
differs for those runs.

## Which data made each figure

| Figure, table | In `figures/` | x-axis | In `data/` |
| --- | --- | --- | --- |
| Figure 6, task 8 (E1) | `scaling` | (a)(b) 4, 8, 16, 32, 64, 128 tasks/min at h = 0.9; (c)(d) h = 0, .25, .5, .75, .9, 1 at 64/min | `eval-e1-rate-SET`, `eval-e1-skew-64-SET` |
| Figure 6, TPC-C (E3) | `scaling-tpcc` | (a)(b) the same rates at skewness 1.5, one warehouse; (c)(d) s = 0, 0.5, 1, 1.5, 2, 2.5 at 64/min, 8 warehouses | `eval-e3-s1.5-SET-r1`, `eval-e3-w8-s<S>-SET-r1` |
| One point of Figure 6 (a)(b) on the real GPT-4o, beside the LLM replay | `real-gpt-4o`; `real-gpt-4o-latency`, how long one call takes on each | the six methods at 32 tasks/min, h = 0.9 | `eval-real-32-SET-M`, M the method; and Figure 6's runs of the point, whose model calls are in `eval-real-32-replay-calls.csv` |
| Success rate, task 8 and TPC-C | `success-rate` | Figure 6's four x-axes | Figure 6's |
| Table 3, task 8 and TPC-C | `table3-booking-cost`, `table3-tpcc-cost` | 32 tasks/min | Figure 6's |
| Figure 7 (a) (E5) | `sensitivity` | d = 0.1, 0.25, 0.5, 1, 2, 4, 5, 8 s | `eval-e5-SET` |
| Figure 7 (b) | `sensitivity` | measured call latency | the paper's own data, not run again: `tau-bench/results/task8-real-w30-h0.9-{gpt-4o-mini,gpt-4o,gpt-5-mini}` |
| Figure 7 (c) (E6) | `sensitivity` | N = 4, 6, 8, 10 calls | `eval-e6-SET` |
| Dory on SSI, 2PL and OCC | `backends` | 2, 4, 8, 16, 32, 64, 128 tasks/min at h = 0.9; in its CSV also 64/min at h = 1 | `eval-e1-dory-{2pl,occ}`, `eval-e1-rate-pg`; h = 1: `eval-e1-dory-h1-{2pl,occ}`, `eval-e1-skew-64-pg` |
| Dory on SSI, 2PL and OCC without the model's time | `backends-db` | the same runs: the time in the tools' SQL, and the latency less the model's time | the same |
| Dory on SSI, 2PL and OCC, TPC-C's requests alone | `backends-rate-tpcc` | 4, 8, 16, 32, 64, 128 tasks/min at skewness 1.5, one warehouse | `eval-e3-s1.5-pg-r1`, `eval-e3-s1.5-{2pl,occ}-dory-r1` (Dory (2PL) at 128: three runs) |
| Dory on SSI, 2PL and OCC, beside TPC-C | `backends-tpcc` | OLTP 100, 200, 300 a second at 4 tasks/min | `eval-e10-s1.5-pg-r1`, `eval-e10-s1.5-{2pl,occ}-dory-r1` (three runs a point) |
| Figure 8, task 8 (E7) | `ablation` | a = 2, 4, 6, 8 calls after the search, at 5 tasks/min | `eval-ablation-pg` |
| Figure 8, TPC-C (E7) | `ablation-tpcc` | s = 1, 1.5, 2, 2.5 at 64/min, 8 warehouses | `eval-ablation-tpcc-s<S>-pg-r<1-3>` (Long-SSI in `-r1`) |
| Figure 9, task 8 (E8) | `hybrid-panels` | OLTP 500, 700, 900 a second at 4 tasks/min; 2, 4, 6, 8, 10, 12 tasks/min at 700 | `eval-e8-SET`, `eval-e8-2pl-dory`; alone: `eval-e8-agents-*`, `eval-e8-oltp-SET`; alone, up to the limit: `eval-e8-agents-limit-SET`, `eval-e8-oltp-limit-SET` |
| Figure 9, TPC-C (E10) | `hybrid-panels-tpcc` | OLTP 100, 200, 300 a second at 4 tasks/min; 2, 4, 6, 8, 12, 16 tasks/min at 200 | `eval-e10-s1.5-SET-r1`; Dory (2PL): `eval-e10-s1.5-2pl-dory-r1` (Dory on both: three runs a point); Long-2PL at skewness 0 and 2.5: `eval-e10-s{0,2.5}-2pl-r1`; alone: `eval-e10-agents-s1.5-SET-r1`, `eval-e10-oltp-SET-r1`; alone, up to the limit: `eval-e10-oltp-limit-SET-r1` |
| Figure 9 for task 8 at seven points a line | `hybrid-panels-seven`, `e8-hybrid-seven.csv` | OLTP 1, 500, 1,000, 1,500, 2,000, 2,500, 3,000 a second at 60 tasks/min; 1, 20, 40, 60, 80, 100, 120 tasks/min at 1,500 | `eval-e8-seven-{pg,2pl,2pl-dory,occ}` |
| Figure 9 for TPC-C at seven points a line | `hybrid-panels-seven-tpcc`, `e10-hybrid-seven-tpcc.csv` | OLTP 1, 100, 200, 300, 400, 500, 600 a second at 45 tasks/min; 1, 15, 30, 45, 60, 75, 90 tasks/min at 300 | `eval-e10-seven-s1.5-SET-r1` (Dory: three runs a point) |
| Figure 9's T-line at 32 and 64 tasks/min, task 8 and TPC-C: a table in the report, no figure | `e8-hybrid-high.csv`, `e10-hybrid-high-tpcc.csv` | 32 and 64 tasks/min beside 700 (task 8) and 200 (TPC-C) OLTP transactions a second | `eval-e8-high-{pg,2pl,2pl-dory}`; `eval-e10-high-s1.5-{pg,2pl,2pl-dory}-r1` (Dory: three runs a point) |

`used_in` in `config/runs.csv` says where each run is used. Four kinds are in no figure: Figure 9's runs of each load
alone, Plain's beside the OLTP load at the eight points and the T-line's at 32 and 64 tasks/min, which are in the report's
tables, and Figure 9's skewness check, whose results are in `RUN_RECORDS.md`. The runs that nothing uses are in the
repository's history (`RUN_RECORDS.md`, last section).

## Draw the figures again

```bash
python final-report/scripts/plot_eval_section7.py    # Figures 6, 7 and 9, Dory's backends, Table 3
python final-report/scripts/plot_eval_ablation.py    # Figure 8
python final-report/scripts/list_runs.py --check     # config/runs.csv against data/ and the figures' numbers
```

They read `data/` and write `figures/` (`--results`, Figure 8's script `--data`, and `--out-dir`, for other places), and need
matplotlib and numpy. The style is the paper's: they import `tau-bench/plots/task8/plot_task8_evaluation.py`, which
also has Figure 7 (b)'s data.

## Run an experiment again

1. Make the databases and their templates (`config/databases.md`).
2. Copy `config/environment.example.sh`, fill it in and source it.
3. Run the commands of the first table. The scripts go to `tau-bench/` or `agent-tpcc/` themselves and write a set into that
   tree's `results/`; a point that is already there is not run again. Each script's header describes its points.
4. Copy the sets into one directory and draw them with `--results`.

The run scripts answer every model call from the LLM replay, whose files are in the repository; no key is needed.
`LLM_REPLAY.md` says how it works and how to use another recording.

## Reading the numbers

- Latency counts from a task's arrival, waits and retries included; a request that timed out counts as its deadline in TPC-C, and with the time until it really ended in task 8.
- Task 8's P95 is interpolated between two requests; TPC-C's is one request's latency. No figure draws P95.
- The CSVs of E1 and E3 have the cost too: model calls, tokens and dollars per succeeded task (all of the point's
  calls over its succeeded tasks, at GPT-4o's list price of 2026-12-19: $2.50, $1.25 cached and $10 a million input,
  cached input and output tokens).
- In TPC-C's sets the fields `model` (`llm-replay:gpt-4o-2024-11-20`) and `model_seconds` (null) of the runs before
  2026-12-20 12:10 UTC were corrected afterwards: they had named the mock client. Paths inside the result files are
  relative to the repository's root. When runs were put into one set, a TPC-C run whose name was there
  already got `-again<N>`, and task 8's `summary.md` and `sweep.csv` were written again. Nothing else was changed.

## Code

| Path | What |
| --- | --- |
| `dory-core/`, `dory-openai-agents/`, `toolspec/` | Dory's runtime, its adapter for the OpenAI Agents SDK, and views and handles |
| `tau-bench/src/premise_bench/task8_openai_agents.py` | Task 8 as an SDK agent: Plain, the long transaction, Long-OCC + Cache, Dory |
| `tau-bench/src/premise_bench/task8_eval_compare.py` | E1 and E8's runner; `task8_openai_agents_compare.py` is E5's, `..._history*.py` E6's, `..._ablation*.py` E7's, `task8_hybrid_ol*.py` E8's OLTP load |
| `tau-bench/src/premise_bench/replay_model.py`, `sampled_model.py` | The LLM replay |
| `agent-tpcc/openai_agents/tpcc_agents.py`, `cross.py` | The TPC-C agent, and E3 and E10's runner |
| `agent-tpcc/openai_agents/go-tpc-open/` | go-tpc's open-loop patches |
