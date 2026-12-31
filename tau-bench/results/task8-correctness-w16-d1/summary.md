# Task8_correctness

## main: 16 threads, forced-overlap

A run is 160 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 5 (5) | 0% (0/50; 0.0-7.1) | 160.0 (800/800) | 35.6 (178/800) | 52% (26/50; 37.4-66.3) | 800/800 | 5.00 | 4.9 / 5.4 | 53 | 0% (0/50; 0.0-7.1) |
| Long-SSI | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 38.52 | 39.4 / 71.2 | 714 | 100% (50/50; 92.9-100.0) |
| Dory | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 5.06 | 5.9 / 7.0 | 62 | 100% (50/50; 92.9-100.0) |

## o0: 16 threads, overlap:0

A run is 160 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 5 (5) | 66% (33/50; 51.2-78.8) | 4.2 (21/800) | 1.2 (6/800) | 88% (44/50; 75.7-95.5) | 800/800 | 5.00 | 4.9 / 5.2 | 51 | 66% (33/50; 51.2-78.8) |
| Long-SSI | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 5.34 | 5.1 / 7.8 | 73 | 100% (50/50; 92.9-100.0) |
| Dory | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 5.00 | 5.9 / 6.3 | 61 | 100% (50/50; 92.9-100.0) |

## o0.25: 16 threads, overlap:0.25

A run is 160 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 5 (5) | 0% (0/50; 0.0-7.1) | 43.8 (219/800) | 5.6 (28/800) | 66% (33/50; 51.2-78.8) | 800/800 | 5.00 | 4.9 / 5.2 | 51 | 0% (0/50; 0.0-7.1) |
| Long-SSI | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 7.12 | 6.9 / 16.9 | 180 | 100% (50/50; 92.9-100.0) |
| Dory | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 5.00 | 5.9 / 6.4 | 62 | 100% (50/50; 92.9-100.0) |

## o0.5: 16 threads, overlap:0.5

A run is 160 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 5 (5) | 0% (0/50; 0.0-7.1) | 82.4 (412/800) | 10.8 (54/800) | 72% (36/50; 57.5-83.8) | 800/800 | 5.00 | 4.8 / 5.2 | 51 | 0% (0/50; 0.0-7.1) |
| Long-SSI | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 13.40 | 13.1 / 33.4 | 355 | 100% (50/50; 92.9-100.0) |
| Dory | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 5.00 | 5.8 / 6.2 | 61 | 100% (50/50; 92.9-100.0) |

## o0.75: 16 threads, overlap:0.75

A run is 160 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 5 (5) | 0% (0/50; 0.0-7.1) | 121.6 (608/800) | 24.6 (123/800) | 58% (29/50; 43.2-71.8) | 800/800 | 5.00 | 4.9 / 5.2 | 52 | 0% (0/50; 0.0-7.1) |
| Long-SSI | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 23.59 | 23.6 / 50.3 | 525 | 100% (50/50; 92.9-100.0) |
| Dory | 5 (5) | 100% (50/50; 92.9-100.0) | 0.0 (0/800) | 0.0 (0/800) | 100% (50/50; 92.9-100.0) | 800/800 | 5.04 | 5.9 / 6.4 | 61 | 100% (50/50; 92.9-100.0) |

## disjoint: 16 threads, disjoint

A run is 160 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 1 (1) | 100% (10/10; 69.2-100.0) | 0.0 (0/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 5.00 | 4.9 / 5.3 | 51 | 100% (10/10; 69.2-100.0) |
| Long-SSI | 1 (1) | 100% (10/10; 69.2-100.0) | 0.0 (0/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 5.06 | 4.8 / 5.1 | 57 | 100% (10/10; 69.2-100.0) |
| Dory | 1 (1) | 100% (10/10; 69.2-100.0) | 0.0 (0/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 5.00 | 5.9 / 6.4 | 62 | 100% (10/10; 69.2-100.0) |

## serial: 1 threads, disjoint

A run is 40 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 1 (1) | 100% (40/40; 91.2-100.0) | 0.0 (0/40) | 0.0 (0/40) | 100% (40/40; 91.2-100.0) | 40/40 | 5.00 | 4.1 / 4.1 | 162 | 100% (40/40; 91.2-100.0) |
| Long-SSI | 1 (1) | 100% (40/40; 91.2-100.0) | 0.0 (0/40) | 0.0 (0/40) | 100% (40/40; 91.2-100.0) | 40/40 | 5.00 | 4.0 / 4.1 | 162 | 100% (40/40; 91.2-100.0) |
| Dory | 1 (1) | 100% (40/40; 91.2-100.0) | 0.0 (0/40) | 0.0 (0/40) | 100% (40/40; 91.2-100.0) | 40/40 | 5.00 | 4.1 / 4.2 | 165 | 100% (40/40; 91.2-100.0) |

## agents-only: 16 threads, forced-overlap, hybrid none

A run is 160 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 1 (1) | 0% (0/10; 0.0-30.8) | 160.0 (160/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 5.00 | 4.9 / 5.4 | 53 | 0% (0/10; 0.0-30.8) |
| Long-SSI | 1 (1) | 100% (10/10; 69.2-100.0) | 0.0 (0/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 35.00 | 36.5 / 67.6 | 682 | 100% (10/10; 69.2-100.0) |
| Dory | 1 (1) | 100% (10/10; 69.2-100.0) | 0.0 (0/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 5.00 | 5.8 / 6.2 | 60 | 100% (10/10; 69.2-100.0) |

## retime-only: 16 threads, disjoint, hybrid ops_retime

A run is 160 tasks; per-run numbers are means over the valid runs, with the total of all their tasks in brackets; shares are over the valid runs' rounds with the 95% Clopper-Pearson interval.

| Mode | Runs (valid) | Serializable rounds | Tasks on a conflict cycle / run | Inv./run | Invariant-preserving rounds | Completed | LLM calls / task | Latency mean / P95 (s) | Run time (s) | Run-clean rate (rounds) |
|---|---|---|---|---|---|---|---|---|---|---|
| Plain | 1 (1) | 100% (10/10; 69.2-100.0) | 0.0 (0/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 5.00 | 4.9 / 5.3 | 51 | 100% (10/10; 69.2-100.0) |
| Long-SSI | 1 (1) | 100% (10/10; 69.2-100.0) | 0.0 (0/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 5.39 | 5.2 / 8.0 | 73 | 100% (10/10; 69.2-100.0) |
| Dory | 1 (1) | 100% (10/10; 69.2-100.0) | 0.0 (0/160) | 0.0 (0/160) | 100% (10/10; 69.2-100.0) | 160/160 | 5.00 | 5.8 / 6.4 | 61 | 100% (10/10; 69.2-100.0) |
