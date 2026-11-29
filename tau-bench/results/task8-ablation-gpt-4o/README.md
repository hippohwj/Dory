# Ablation of Dory's optimizations on task 8, gpt-4o

Step 13 of the ablation (the Claude Doc "Dory Optimizations and Ablation
Design", tab "Implementation: plan and effort", section "Step 13 as it will
run"): the sweep, 32 runs, and the no-conflict control, 4 runs. All 36 runs
are valid, with no agent errors, no HTTP retries and no rate limits: 41,407
LLM calls, about $189 at gpt-4o's list price, about 2 hours (2026-11-23,
07:53 to 10:17 UTC). This directory is the summary of both
(`task8_ablation_compare summarize`); the runs are in
`task8-ablation-sweep-gpt-4o` and `task8-ablation-control-private-gpt-4o`.

## Setup

- **Task:** task 8's history family with K = 7 earlier reservations, so
  N = 10 LLM calls a task without conflicts. a is the number of LLM calls
  after the search (2, 4, 6, 8: the search moves earlier).
- **Agents:** ReAct (task8_dory's `dory` variant: every call sees the whole
  history) and the workflow agent (`dory-facts` with the declared-input
  view: each call sees only the entries its stage declares).
- **Lines, each adding one optimization:** C0 base (prefix repair, raw
  search, no early check), C1 +lineage (selective repair), C2 +predicate
  (the search returns seat flags, not counts), C3 +early check (repair
  as soon as the search's result changed).
- **Condition:** 16 workers with 2 tasks each, hotspot:0.9, b_oltp beside
  them at ratio 1 (16 threads, think 28 s, the fine fare grid), seed 0,
  d = 0, a 300 s deadline per task, gpt-4o at temperature 0 with JSON
  mode. The control: private dates, no b_oltp, C0 and C3 at a = 8.
- **Differences from the design:** the deadline is 300 s, not 5,400 s
  (base-line points where tasks timed out are lower bounds); ReAct C1 ran
  at a = 6 and 8 too; only the sweep and four control runs ran. The
  early-check repeats are future work (the doc's to-do); the other
  stages were not run.

## Latency and LLM calls

Mean latency over all tasks (a timed-out task counts at about 300 s), then
LLM calls per task; in brackets, the tasks of 32 that hit the deadline.

| agent | a | C0 base | C1 +lineage | C2 +predicate | C3 +early check |
|---|---|---|---|---|---|
| ReAct | 2 | 63.8 s, 30 | 51.8 s, 26 | 20.4 s, 12 | 37.9 s, 12 |
| ReAct | 4 | 108.0 s, 61 (1) | 101.9 s, 59 | 30.6 s, 19 | 27.9 s, 17 |
| ReAct | 6 | 148.2 s, 95 (3) | 140.3 s, 89 (3) | 48.3 s, 29 | 36.5 s, 24 |
| ReAct | 8 | 180.3 s, 116 (12) | 178.1 s, 114 (11) | 66.2 s, 42 | 41.9 s, 30 |
| workflow | 2 | 46.3 s, 26 | 34.6 s, 20 | 17.9 s, 12 | 19.5 s, 11 |
| workflow | 4 | 94.2 s, 58 (1) | 40.7 s, 23 | 19.3 s, 13 | 16.5 s, 11 |
| workflow | 6 | 132.2 s, 88 (4) | 42.2 s, 24 | 21.6 s, 14 | 17.7 s, 11 |
| workflow | 8 | 178.4 s, 119 (8) | 45.1 s, 25 | 20.4 s, 13 | 18.2 s, 11 |

Without conflicts (the control, a = 8) a task takes 14.3 to 15.6 s for
its 10 calls:

| agent | line | latency, mean | p95 | calls | cost |
|---|---|---|---|---|---|
| ReAct | C0 | 14.5 s | 17.3 s | 10 | $1.48 |
| ReAct | C3 | 15.6 s | 21.2 s | 10 | $1.57 |
| workflow | C0 | 14.6 s | 17.2 s | 10 | $1.16 |
| workflow | C3 | 14.3 s | 16.7 s | 10 | $1.09 |

## The steps of the stack

Ratios of mean latency (first over second; for C2 to C3 the change).
"≥": C0 had tasks at the deadline and the other line none, so the ratio is
a lower bound; where both had (ReAct C0 and C1 at a = 6 and 8) it is
neither.

| agent | a | C0 to C1 | C1 to C2 | C2 to C3 | C0 to C3 |
|---|---|---|---|---|---|
| ReAct | 2 | 1.23x | 2.54x | +86% | 1.7x |
| ReAct | 4 | ≥ 1.06x | 3.33x | −9% | ≥ 3.9x |
| ReAct | 6 | 1.06x | 2.90x | −24% | ≥ 4.1x |
| ReAct | 8 | 1.01x | 2.69x | −37% | ≥ 4.3x |
| workflow | 2 | 1.34x | 1.94x | +9% | 2.4x |
| workflow | 4 | ≥ 2.32x | 2.11x | −15% | ≥ 5.7x |
| workflow | 6 | ≥ 3.13x | 1.95x | −18% | ≥ 7.5x |
| workflow | 8 | ≥ 3.96x | 2.21x | −11% | ≥ 9.8x |

- **Lineage (C0 to C1)** helps the workflow agent, more the earlier the
  search (1.3 to at least 4.0 times), and does nothing for ReAct, whose
  every call sees the search, so every call after it is affected.
- **The predicate search (C1 to C2)** halves the latency or better for
  both agents (1.9 to 3.3 times): seat holds and bookings no longer
  change what the search returns.
- **The early check (C2 to C3)** saves 9 to 37% for ReAct at a = 4 to 8,
  more the longer the window, and 11 to 18% for the workflow agent. Each
  point is one run on one seed; the pilot's runs of the same configuration
  differed by about 20 s, so these are not precise.
- **ReAct C3 at a = 2 is slower than C2** (B10 in
  `TASK8_ABLATION_BUGFIXES.md`, open): its bookings outside V met 2.2
  serialization failures a task (C2: 0.06), and the slowest tasks spent 6
  to 11 s in the booking step. No other C3 point shows it.

## Cost per data point

LLM calls and cost at gpt-4o's list price ($2.50 per million input
tokens, $1.25 cached, $10 output):

| agent | a | C0 | C1 | C2 | C3 |
|---|---|---|---|---|---|
| ReAct | 2 | 959, $6.22 | 845, $4.79 | 386, $1.84 | 390, $1.78 |
| ReAct | 4 | 1,938, $10.29 | 1,884, $9.76 | 596, $3.00 | 553, $2.58 |
| ReAct | 6 | 3,048, $15.25 | 2,860, $13.85 | 927, $4.62 | 770, $3.27 |
| ReAct | 8 | 3,700, $19.06 | 3,634, $17.94 | 1,344, $7.12 | 963, $3.71 |
| workflow | 2 | 824, $3.62 | 634, $2.70 | 378, $1.29 | 363, $1.26 |
| workflow | 4 | 1,847, $7.27 | 729, $3.40 | 404, $1.42 | 349, $1.13 |
| workflow | 6 | 2,830, $9.89 | 765, $3.66 | 436, $1.59 | 361, $1.22 |
| workflow | 8 | 3,822, $12.81 | 791, $4.02 | 430, $1.65 | 367, $1.28 |

The sweep: 40,127 calls, $183.28; the control: 1,280 calls, $5.30. The base
lines made 0.62 to 0.72 of the calls the design's event model predicted,
the optimized lines 0.9 to 1.4.

## Figures

`plots/task8/plot_task8_ablation.py --results task8-ablation-gpt-4o` draws
`plots/task8/figures/task8-ablation-*`: per agent, latency and LLM calls
per task against a, C0 to C3 on a log scale, each line one shade of the
agent's colour from light (C0) to dark (C3). Base-line points at a = 4 to
8 include tasks stopped at the deadline (the brackets above).

## How it was run

From `tau-bench/`, with `python -m premise_bench.task8_ablation_compare`:

    run --stage ablation-sweep --agents react --lines C0 --positions 8 \
        --output results/task8-ablation-sweep-gpt-4o --max-calls 23000
    run --stage ablation-sweep --output results/task8-ablation-sweep-gpt-4o --resume --max-calls 71000
    run --stage ablation-control-private --lines C0,C3 --positions 8 --seeds 0 \
        --output results/task8-ablation-control-private-gpt-4o --max-calls 24000
    summarize results/task8-ablation-sweep-gpt-4o results/task8-ablation-control-private-gpt-4o \
        --output results/task8-ablation-gpt-4o

The first run measured the most expensive point before the rest. The model
check with the same prompts (`task8-ablation-model-check/model_check_gpt-4o.json`)
booked 16 of 16; gpt-4o-mini booked none (`model_check_gpt-4o-mini.json`).
