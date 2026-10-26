# Task 7 fixed-concurrency comparison: three Dory implementations

This report is generated from the saved run files of this directory (dory-tau2.json, dory-dbos.json, dory-langgraph.json) and the [manifest](manifest.json); `python -m dory_tau2.task7 report <this directory>` rebuilds it, figures included, without running anything. It follows the metrics, tables and figures of the earlier AoD report (branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z/comparison.md). Metric definitions and aggregation rules are at the end.

Run settings: PostgreSQL 16.11 (Debian 16.11-1.pgdg13+1); SERIALIZABLE; scripted responses; `scripted_delay=10 s`; `reasoning_delay=10 s`; seed 0; 16 background workers plus one foreground worker; arrival jitter 0–50 ms; Dory: 8 validates maximum per task, and a step that returns another result for the same input 3 times fails the workflow (`max_step_deviations=3`, Dory's default then); workflow deadline 1800 s. The methods ran one after another in this order: dory-tau2, dory-dbos, dory-langgraph, each against a fresh copy of the airline tables.

Each worker receives one logical task and stops after committing or giving up; validations and repairs belong to that task. These are single finite-batch observations with scripted model calls, not live-model or sustained-throughput measurements. The background reasoning inputs do not change under the counter updates, so their outputs can be reused. No confidence intervals are estimated.

| Method | How it runs the workload |
| --- | --- |
| dory-tau2 | Foreground: τ²'s orchestrator on the dory_tau2 adapter (generate() a compute step, each tool call a db step). Background: the Dory Runtime interface called directly. |
| dory-dbos | An ordinary DBOS application with Dory on: @DBOS.workflow(dory=True), model calls in @DBOS.step(dory=True) through the OpenAI client, SQL in @ds.transaction(). |
| dory-langgraph | Ordinary LangGraph graphs wrapped by dory_langgraph: model nodes {"dory": "compute"} with ChatOpenAI, SQL nodes {"dory": "db"}; one invoke, one workflow. |

| Task type | Submitted per method | Workflow IDs | Work |
| --- | --- | --- | --- |
| Foreground | 1 | `task7` | Airline conversation: retrieve details, confirm, upgrade XEHM4B, cancel XEHM4B and 59XX6W, and refund (8 agent and 3 user model calls when nothing is repeated). |
| Price update | 8 | `background-0, 2, 4, 6, 8, 10, 12, 14` | Two reasoning stages, then increment HAT005 / 2024-05-20 business price by $1. |
| Baggage update | 8 | `background-1, 3, 5, 7, 9, 11, 13, 15` | Two reasoning stages, then increment 59XX6W.total_baggages by one. |

The four figures summarize the run before the detailed tables, one color per method throughout. The raw data is kept as CSV: [plotted values](figures/task_type_metrics.csv) (the reference's columns), [one row per task](figures/task_metrics.csv) and [one row per validation transaction](figures/transactions.csv).

**Figure 1: End-to-end time per task type.** Mean time to commit or give up over all submitted tasks, including failed validations and repairs; committed/submitted counts under each value. [PDF](figures/01_e2e_latency.pdf).

![Figure 1: End-to-end time per task type.](figures/01_e2e_latency.png)

**Figure 2: Successful-task goodput per task type.** Committed tasks of the type divided by the method's whole-experiment window (dory-tau2 114.336 s; dory-dbos 113.759 s; dory-langgraph 113.552 s). Finite-batch rates. [PDF](figures/02_goodput.pdf).

![Figure 2: Successful-task goodput per task type.](figures/02_goodput.png)

**Figure 3: Accumulated aborted-transaction time per task type.** Sum of each task's validation transactions that did not commit, averaged over all submitted tasks. This is time spent inside transactions that rolled back, not the time to roll back. [PDF](figures/03_aborted_transaction_time.pdf).

![Figure 3: Accumulated aborted-transaction time per task type.](figures/03_aborted_transaction_time.png)

**Figure 4: New model calls per task type.** Mean calls actually made per submitted task, including failed validations and repairs, excluding reused outputs. Foreground counts combine agent and simulated-user calls. [PDF](figures/04_model_calls.pdf).

![Figure 4: New model calls per task type.](figures/04_model_calls.png)

All durations below are seconds. Rates use unrounded counts and times. `N/A` denotes an undefined value (a zero denominator), never an assumed zero. Unless a column explicitly selects committed or failed tasks, averages include every submitted task of that type. The foreground has one sample, so its mean, minimum and maximum coincide.

**Task outcomes and E2E latency are reported separately for each type.** All-task E2E is time until commit or giveup. Successful-task E2E still includes every earlier failed validation and repair.

| Method | Task type | Submitted | Committed | Failed | Task failure rate |
| --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 1 | 1 | 0 | 0/1 (0.00%) |
| dory-tau2 | Price update | 8 | 3 | 5 | 5/8 (62.50%) |
| dory-tau2 | Baggage update | 8 | 3 | 5 | 5/8 (62.50%) |
| dory-dbos | Foreground | 1 | 1 | 0 | 0/1 (0.00%) |
| dory-dbos | Price update | 8 | 3 | 5 | 5/8 (62.50%) |
| dory-dbos | Baggage update | 8 | 3 | 5 | 5/8 (62.50%) |
| dory-langgraph | Foreground | 1 | 1 | 0 | 0/1 (0.00%) |
| dory-langgraph | Price update | 8 | 3 | 5 | 5/8 (62.50%) |
| dory-langgraph | Baggage update | 8 | 3 | 5 | 5/8 (62.50%) |

| Method | Task type | All-task E2E mean / min / max (s) | Successful-task E2E mean / min / max (s) | Mean time to giveup (s) |
| --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 114.317 / 114.317 / 114.317 | 114.317 / 114.317 / 114.317 | N/A |
| dory-tau2 | Price update | 23.352 / 21.731 / 23.898 | 22.544 / 21.731 / 23.366 | 23.838 |
| dory-tau2 | Baggage update | 23.858 / 22.018 / 24.465 | 22.958 / 22.018 / 23.871 | 24.398 |
| dory-dbos | Foreground | 113.741 / 113.741 / 113.741 | 113.741 / 113.741 / 113.741 | N/A |
| dory-dbos | Price update | 22.931 / 21.246 / 23.460 | 22.105 / 21.246 / 22.956 | 23.426 |
| dory-dbos | Baggage update | 23.340 / 21.558 / 23.948 | 22.410 / 21.558 / 23.360 | 23.898 |
| dory-langgraph | Foreground | 113.533 / 113.533 / 113.533 | 113.533 / 113.533 / 113.533 | N/A |
| dory-langgraph | Price update | 22.877 / 21.184 / 23.436 | 22.030 / 21.184 / 22.943 | 23.385 |
| dory-langgraph | Baggage update | 23.408 / 21.460 / 24.029 | 22.482 / 21.460 / 23.461 | 23.963 |

**Goodput uses two explicit observation windows.** Whole-experiment goodput is the primary measure: all three types share the same denominator within a method, so their goodputs add up. Type-batch goodput describes each type until its own last worker finishes. Both windows include workers that give up.

| Method | Task type | Whole-experiment window (s) | Whole-experiment goodput (tasks/s) | Type-batch window (s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 114.335770 | 0.008746 | 114.335770 | 0.008746 |
| dory-tau2 | Price update | 114.335770 | 0.026239 | 23.923326 | 0.125401 |
| dory-tau2 | Baggage update | 114.335770 | 0.026239 | 24.478382 | 0.122557 |
| dory-dbos | Foreground | 113.758821 | 0.008791 | 113.758821 | 0.008791 |
| dory-dbos | Price update | 113.758821 | 0.026372 | 23.502181 | 0.127648 |
| dory-dbos | Baggage update | 113.758821 | 0.026372 | 23.955367 | 0.125233 |
| dory-langgraph | Foreground | 113.551770 | 0.008807 | 113.551770 | 0.008807 |
| dory-langgraph | Price update | 113.551770 | 0.026420 | 23.480308 | 0.127767 |
| dory-langgraph | Baggage update | 113.551770 | 0.026420 | 24.051966 | 0.124730 |

**Abort rates count validation transactions, while failure rates count logical tasks.** An attempt is one validation transaction V; prepare and repair run outside V and are not attempts. A V ends without committing on a database conflict, after which Dory validates the same memo again, or on a deviation (a replayed step's result changed), after which Dory repairs and validates again. The deviation rollback is Dory's counterpart of the reference's cache-miss rollback.

| Method | Task type | Attempts total / mean per task | Database-conflict abort rate | Deviation rollback rate | Overall attempt-abort rate |
| --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-tau2 | Price update | 39 / 4.875 | 18/39 (46.15%) | 13/39 (33.33%) | 36/39 (92.31%) |
| dory-tau2 | Baggage update | 46 / 5.750 | 25/46 (54.35%) | 13/46 (28.26%) | 43/46 (93.48%) |
| dory-dbos | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-dbos | Price update | 38 / 4.750 | 17/38 (44.74%) | 13/38 (34.21%) | 35/38 (92.11%) |
| dory-dbos | Baggage update | 44 / 5.500 | 23/44 (52.27%) | 13/44 (29.55%) | 41/44 (93.18%) |
| dory-langgraph | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-langgraph | Price update | 37 / 4.625 | 16/37 (43.24%) | 13/37 (35.14%) | 34/37 (91.89%) |
| dory-langgraph | Baggage update | 45 / 5.625 | 24/45 (53.33%) | 13/45 (28.89%) | 42/45 (93.33%) |

**Model-call accounting includes calls from failed validations and repairs.** New calls are the calls actually made, counted where they are made; outputs Dory takes from its memo are not calls. Actual call time is the measured duration of those calls; nominal time is the call counts times the configured delays.

| Method | Task type | Mean new agent calls/task | Mean new user calls/task | Mean new background calls/task | Mean all new calls/task | Mean actual call time/task (s) | Mean nominal simulated-call time/task (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.002 | 110.000 |
| dory-tau2 | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.000 | 20.000 |
| dory-tau2 | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-dbos | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.001 | 110.000 |
| dory-dbos | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-dbos | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-langgraph | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.002 | 110.000 |
| dory-langgraph | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-langgraph | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.002 | 20.000 |

**The aborted-transaction duration comparison reports the cost of rolled-back transactions.** It includes every validation transaction that did not commit, whether the task eventually commits or gives up, and averages over all submitted tasks. It excludes the committed transaction, prepare and repair outside transactions, and backoff.

| Task type | dory-tau2 mean accumulated aborted transactions (s/task) | dory-dbos mean accumulated aborted transactions (s/task) | dory-langgraph mean accumulated aborted transactions (s/task) |
| --- | --- | --- | --- |
| Foreground | 0.000000 | 0.000000 | 0.000000 |
| Price update | 0.731327 | 0.789902 | 0.805734 |
| Baggage update | 0.934014 | 0.975739 | 0.973478 |

**Timing and reuse summaries use all submitted tasks of each type.** Every component is measured from the times of Dory's events: preparation is the first run of the workflow function outside V, validation the sum of all V (committed or not), repair the runs of the function in repair, backoff Dory's waits before validating again after a conflict; other overhead is the rest of the task's E2E.

| Method | Task type | Mean preparation (s) | Mean accumulated validation transactions (s) | Mean accumulated repair (s) | Mean retry backoff (s) | Mean other overhead (s) |
| --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 112.705518 | 0.596612 | 0.000000 | 0.000000 | 1.015305 |
| dory-tau2 | Price update | 20.831399 | 0.820274 | 0.602924 | 0.312500 | 0.785282 |
| dory-tau2 | Baggage update | 20.807623 | 1.023216 | 0.746634 | 0.450000 | 0.830455 |
| dory-dbos | Foreground | 112.692597 | 0.596216 | 0.000000 | 0.000000 | 0.451782 |
| dory-dbos | Price update | 20.680535 | 0.884259 | 0.636359 | 0.287500 | 0.442026 |
| dory-dbos | Baggage update | 20.686781 | 1.055720 | 0.718596 | 0.425000 | 0.453755 |
| dory-langgraph | Foreground | 112.838109 | 0.579573 | 0.000000 | 0.000000 | 0.115772 |
| dory-langgraph | Price update | 20.884041 | 0.898841 | 0.713344 | 0.250000 | 0.130484 |
| dory-langgraph | Baggage update | 20.894820 | 1.065650 | 0.892257 | 0.418750 | 0.136369 |

| Method | Task type | Repairs total / mean per task | Memo reuses total / mean per task | Deviation rollback rate |
| --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-tau2 | Price update | 13 / 1.625 | 104 / 13.000 | 13/39 (33.33%) |
| dory-tau2 | Baggage update | 13 / 1.625 | 118 / 14.750 | 13/46 (28.26%) |
| dory-dbos | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-dbos | Price update | 13 / 1.625 | 102 / 12.750 | 13/38 (34.21%) |
| dory-dbos | Baggage update | 13 / 1.625 | 114 / 14.250 | 13/44 (29.55%) |
| dory-langgraph | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-langgraph | Price update | 13 / 1.625 | 100 / 12.500 | 13/37 (35.14%) |
| dory-langgraph | Baggage update | 13 / 1.625 | 116 / 14.500 | 13/45 (28.89%) |

**The following dory-tau2 tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 114.317 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.002 | 110.000 |
| background-0 | Price update | Committed | 21.731 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-2 | Price update | Giveup | 23.842 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-4 | Price update | Committed | 22.535 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-6 | Price update | Giveup | 23.833 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-8 | Price update | Committed | 23.366 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-10 | Price update | Giveup | 23.791 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-12 | Price update | Giveup | 23.898 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-14 | Price update | Giveup | 23.823 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-1 | Baggage update | Giveup | 24.369 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-3 | Baggage update | Giveup | 24.465 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-5 | Baggage update | Giveup | 24.445 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-7 | Baggage update | Committed | 23.871 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-9 | Baggage update | Committed | 22.018 | 2 | 1 | 0 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.003 | 20.000 |
| background-11 | Baggage update | Giveup | 24.356 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-13 | Baggage update | Committed | 22.985 | 4 | 2 | 1 | 3/4 (75.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-15 | Baggage update | Giveup | 24.354 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.705518 | 0.596612 | 0.000000 | 0.000000 | 1.015305 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.819300 | 0.273858 | 0.000000 | 0.000000 | 0.637691 | 0 | 2 | 0/1 (0.00%) |
| background-2 | 20.693375 | 0.953187 | 0.848426 | 0.450000 | 0.897429 | 2 | 16 | 2/6 (33.33%) |
| background-4 | 20.710878 | 0.530579 | 0.323526 | 0.050000 | 0.919698 | 1 | 8 | 1/3 (33.33%) |
| background-6 | 20.668184 | 1.006276 | 0.819160 | 0.450000 | 0.889542 | 2 | 16 | 2/6 (33.33%) |
| background-8 | 20.740458 | 0.822650 | 0.675974 | 0.200000 | 0.926623 | 2 | 14 | 2/5 (40.00%) |
| background-10 | 20.623308 | 1.097398 | 0.685642 | 0.450000 | 0.935142 | 2 | 16 | 2/6 (33.33%) |
| background-12 | 21.049740 | 0.923885 | 0.781812 | 0.450000 | 0.692615 | 2 | 16 | 2/6 (33.33%) |
| background-14 | 21.345946 | 0.954360 | 0.688856 | 0.450000 | 0.383517 | 2 | 16 | 2/6 (33.33%) |
| background-1 | 21.078636 | 1.187721 | 0.880132 | 0.650000 | 0.572686 | 2 | 18 | 2/7 (28.57%) |
| background-3 | 20.615057 | 1.321411 | 0.942772 | 0.650000 | 0.936129 | 2 | 18 | 2/7 (28.57%) |
| background-5 | 20.794536 | 1.180310 | 0.928208 | 0.650000 | 0.892004 | 2 | 18 | 2/7 (28.57%) |
| background-7 | 20.883295 | 1.037763 | 1.129852 | 0.150000 | 0.669874 | 2 | 14 | 2/5 (40.00%) |
| background-9 | 20.678843 | 0.401516 | 0.000000 | 0.050000 | 0.887428 | 0 | 4 | 0/2 (0.00%) |
| background-11 | 20.744778 | 1.202466 | 0.840135 | 0.650000 | 0.918852 | 2 | 18 | 2/7 (28.57%) |
| background-13 | 20.869710 | 0.776301 | 0.322417 | 0.150000 | 0.866561 | 1 | 10 | 1/4 (25.00%) |
| background-15 | 20.796133 | 1.078237 | 0.929555 | 0.650000 | 0.900111 | 2 | 18 | 2/7 (28.57%) |

dory-tau2 giveups: background-1: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-2: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-3: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-5: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-6: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-10: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-11: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-12: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-14: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-15: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input.

**The following dory-dbos tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 113.741 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.001 | 110.000 |
| background-0 | Price update | Giveup | 23.460 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-2 | Price update | Committed | 21.246 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-4 | Price update | Committed | 22.956 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-6 | Price update | Giveup | 23.365 | 5 | 2 | 2 | 5/5 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-8 | Price update | Committed | 22.113 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-10 | Price update | Giveup | 23.453 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-12 | Price update | Giveup | 23.411 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-14 | Price update | Giveup | 23.441 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-1 | Baggage update | Giveup | 23.948 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-3 | Baggage update | Giveup | 23.835 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-5 | Baggage update | Committed | 22.311 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-7 | Baggage update | Giveup | 23.916 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-9 | Baggage update | Committed | 23.360 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-11 | Baggage update | Giveup | 23.898 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-13 | Baggage update | Committed | 21.558 | 2 | 1 | 0 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-15 | Baggage update | Giveup | 23.892 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.692597 | 0.596216 | 0.000000 | 0.000000 | 0.451782 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.681876 | 1.094976 | 0.782614 | 0.450000 | 0.450333 | 2 | 16 | 2/6 (33.33%) |
| background-2 | 20.602936 | 0.275600 | 0.000000 | 0.000000 | 0.367793 | 0 | 2 | 0/1 (0.00%) |
| background-4 | 20.782492 | 0.813305 | 0.709295 | 0.200000 | 0.450572 | 2 | 14 | 2/5 (40.00%) |
| background-6 | 20.714850 | 0.974093 | 0.970704 | 0.250000 | 0.455539 | 2 | 14 | 2/5 (40.00%) |
| background-8 | 20.645056 | 0.641433 | 0.353364 | 0.050000 | 0.423490 | 1 | 8 | 1/3 (33.33%) |
| background-10 | 20.757957 | 0.987077 | 0.806430 | 0.450000 | 0.451833 | 2 | 16 | 2/6 (33.33%) |
| background-12 | 20.659519 | 1.112443 | 0.734097 | 0.450000 | 0.455199 | 2 | 16 | 2/6 (33.33%) |
| background-14 | 20.599592 | 1.175145 | 0.734367 | 0.450000 | 0.481450 | 2 | 16 | 2/6 (33.33%) |
| background-1 | 20.741210 | 1.182667 | 0.854311 | 0.700000 | 0.470224 | 2 | 18 | 2/7 (28.57%) |
| background-3 | 20.794104 | 1.184713 | 0.984805 | 0.400000 | 0.471322 | 2 | 16 | 2/6 (33.33%) |
| background-5 | 20.754481 | 0.703660 | 0.369796 | 0.050000 | 0.433513 | 1 | 8 | 1/3 (33.33%) |
| background-7 | 20.692641 | 1.174079 | 0.865380 | 0.700000 | 0.484003 | 2 | 18 | 2/7 (28.57%) |
| background-9 | 20.676836 | 1.140674 | 0.956043 | 0.150000 | 0.436169 | 2 | 14 | 2/5 (40.00%) |
| background-11 | 20.612905 | 1.346892 | 0.827413 | 0.650000 | 0.460746 | 2 | 18 | 2/7 (28.57%) |
| background-13 | 20.583559 | 0.488877 | 0.000000 | 0.050000 | 0.435619 | 0 | 4 | 0/2 (0.00%) |
| background-15 | 20.638511 | 1.224197 | 0.891020 | 0.700000 | 0.438443 | 2 | 18 | 2/7 (28.57%) |

dory-dbos giveups: background-0: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-1: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-3: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-6: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-7: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-10: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-11: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-12: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-14: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input; background-15: DoryError: NONDETERMINISTIC_STEP: DbosMethod.start.<locals>.read_counter gave another result 3 times with the same input.

**The following dory-langgraph tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 113.533 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.002 | 110.000 |
| background-0 | Price update | Giveup | 23.338 | 5 | 2 | 2 | 5/5 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-2 | Price update | Giveup | 23.432 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-4 | Price update | Giveup | 23.391 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-6 | Price update | Committed | 21.963 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.005 | 20.000 |
| background-8 | Price update | Giveup | 23.436 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-10 | Price update | Committed | 22.943 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-12 | Price update | Giveup | 23.327 | 5 | 2 | 2 | 5/5 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-14 | Price update | Committed | 21.184 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-1 | Baggage update | Committed | 23.461 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-3 | Baggage update | Giveup | 23.897 | 6 | 3 | 2 | 6/6 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-5 | Baggage update | Committed | 22.526 | 4 | 2 | 1 | 3/4 (75.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-7 | Baggage update | Committed | 21.460 | 2 | 1 | 0 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.003 | 20.000 |
| background-9 | Baggage update | Giveup | 23.965 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-11 | Baggage update | Giveup | 24.029 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.006 | 20.000 |
| background-13 | Baggage update | Giveup | 24.005 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-15 | Baggage update | Giveup | 23.919 | 7 | 4 | 2 | 7/7 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.838109 | 0.579573 | 0.000000 | 0.000000 | 0.115772 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.970254 | 1.008733 | 1.013444 | 0.200000 | 0.145745 | 2 | 14 | 2/5 (40.00%) |
| background-2 | 20.782751 | 1.240250 | 0.806807 | 0.450000 | 0.152559 | 2 | 16 | 2/6 (33.33%) |
| background-4 | 20.899142 | 0.952892 | 0.934322 | 0.450000 | 0.154219 | 2 | 16 | 2/6 (33.33%) |
| background-6 | 20.842088 | 0.595716 | 0.355048 | 0.050000 | 0.119975 | 1 | 8 | 1/3 (33.33%) |
| background-8 | 20.852174 | 1.165375 | 0.819964 | 0.450000 | 0.148173 | 2 | 16 | 2/6 (33.33%) |
| background-10 | 20.921039 | 0.913050 | 0.784805 | 0.200000 | 0.124252 | 2 | 14 | 2/5 (40.00%) |
| background-12 | 20.962837 | 1.028589 | 0.992361 | 0.200000 | 0.142739 | 2 | 14 | 2/5 (40.00%) |
| background-14 | 20.842046 | 0.286124 | 0.000000 | 0.000000 | 0.056214 | 0 | 2 | 0/1 (0.00%) |
| background-1 | 20.884785 | 0.935889 | 1.360843 | 0.150000 | 0.129798 | 2 | 14 | 2/5 (40.00%) |
| background-3 | 20.850311 | 1.169589 | 1.326769 | 0.400000 | 0.150206 | 2 | 16 | 2/6 (33.33%) |
| background-5 | 20.779160 | 0.969657 | 0.517571 | 0.150000 | 0.109769 | 1 | 10 | 1/4 (25.00%) |
| background-7 | 20.835255 | 0.479910 | 0.000000 | 0.050000 | 0.094710 | 0 | 4 | 0/2 (0.00%) |
| background-9 | 20.906199 | 1.222634 | 1.027984 | 0.650000 | 0.158481 | 2 | 18 | 2/7 (28.57%) |
| background-11 | 20.940700 | 1.143598 | 1.146250 | 0.650000 | 0.148699 | 2 | 18 | 2/7 (28.57%) |
| background-13 | 20.984247 | 1.168285 | 1.053890 | 0.650000 | 0.148863 | 2 | 18 | 2/7 (28.57%) |
| background-15 | 20.977899 | 1.435641 | 0.704750 | 0.650000 | 0.150423 | 2 | 18 | 2/7 (28.57%) |

dory-langgraph giveups: background-0: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-2: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-3: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-4: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-8: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-9: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-11: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-12: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-13: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input; background-15: DoryError: NONDETERMINISTIC_STEP: read_counter gave another result 3 times with the same input.

**Correctness is checked independently of performance and task failure rates.** Giveups do not invalidate correctly applied committed increments; they remain visible in the task outcomes above.

| Method | Receipts match commits | No lost counter updates | Independent tool replay matches | Tool calls replayed | Combined concurrency checks | Foreground DB goals |
| --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Pass | Pass | Pass | 6 | Pass | Pass |
| dory-dbos | Pass | Pass | Pass | 6 | Pass | Pass |
| dory-langgraph | Pass | Pass | Pass | 6 | Pass | Pass |

| Method | Business price expected / actual | Baggage count expected / actual |
| --- | --- | --- |
| dory-tau2 | 349 / 349 | 3 / 3 |
| dory-dbos | 349 / 349 | 3 / 3 |
| dory-langgraph | 349 / 349 | 3 / 3 |

These database checks do not score τ²'s policy or communication reward; `tau2_reward` remains unscored (`null`), as in the reference: its gold answers assume a database this workload changes.

**Metric definitions and aggregation rules follow.** They apply to the summaries and individual-task tables above. For a method and task type k, let N_k be submitted logical tasks, C_k committed tasks, F_k failed tasks and A_k the sum of validation transactions; t0 is the shared release time, f_i each task's finish time and L_i its E2E.

| Metric or field | Definition and denominator |
| --- | --- |
| Task type / task ID / method | Foreground is task7; even background IDs update the price, odd IDs the baggage count. Each method runs all workflows of its run. |
| Submitted tasks | N_k: logical workflows of the type. Validations and repairs do not create new tasks. |
| Committed tasks / Committed outcome | C_k: tasks whose workflow committed atomically with its receipt, its dory_meta.workflow_status row in state SUCCESS. |
| Failed tasks / Giveup outcome | F_k: tasks that ended without committing, with the Dory error listed under the method's tables. |
| Task failure rate | F_k / N_k. |
| Individual-task E2E | L_i: from the call of the method's workflow (after the arrival jitter) until it returns or raises. Includes prepare, all validations, repairs, model waits and backoff; excludes table setup and evaluation. |
| All-task / successful-task E2E, mean time to giveup | Mean, minimum and maximum of L_i over all N_k tasks; the same over the C_k committed tasks; the mean over the F_k failed tasks. N/A when the set is empty. |
| Whole-experiment window / goodput | T = max(f_i − t0) over all workflows of the method's run; goodput C_k / T. The three types' goodputs add up to the run's. |
| Type-batch window / goodput | T_k = max(f_i − t0) over the type's tasks, giveups included; goodput C_k / T_k. Not additive across types. |
| Transaction attempts | Validation transactions V, within the limits of the run settings; prepare and repair are not attempts. A_k is their sum. |
| Database-conflict aborts / rate | V ended by a serialization failure or deadlock, logged as "validate again". Rate = conflicts / A_k. |
| Deviation rollback rate | V rolled back because a replayed db step returned another result than recorded, logged as "deviation(s) … roll back V"; Dory then repairs. / A_k. The reference's AoD counted cache-miss rollbacks here instead. |
| Overall attempt-abort rate | Attempts that did not commit, for any cause, / A_k. |
| STALLED | A workflow whose validates kept failing while nothing at all was committed on the database for 30 s; it does not occur while others keep committing. |
| New agent / user / background calls | Model calls actually made, counted where they are made: the scripted model server for the foreground, the reasoning function for the background. They include calls of failed validations and repairs and exclude outputs taken from Dory's memo. |
| Actual / nominal call time | The measured duration of those calls (each waits its configured delay); nominal = (agent + user calls) × 10 s + background calls × 10 s. |
| Preparation | From the first "PREPARE run the function" event to the end of that run: the function outside V, its db steps in transactions that are rolled back, its model calls. |
| Accumulated validation transactions | Sum of every V: from "begin V" to the committed outcome, the rollback after deviations, or the conflict. |
| Accumulated repair | Sum of the runs of the function in repair, outside V. |
| Retry backoff | Dory's waits before validating again after a conflict. |
| Other overhead | E2E minus preparation, validation transactions, repair and backoff: taking the workflow, the host's own bookkeeping, checking progress, and time between phases. |
| Repairs | Runs of the function in repair after deviations. |
| Memo reuses | Compute steps that returned a recorded output instead of calling the model: taken in V, or claimed or reused in repair. More validations mean more reuses; they are events, not distinct calls. |
| Accumulated aborted-transaction time | Sum of the durations of a task's validation transactions that did not commit, averaged over N_k. Excludes the committed transaction, prepare, repair and backoff. |
| Receipts match commits | The SUCCESS rows of the run's tenant equal the set of workflows reported committed. |
| No lost counter updates | Final price and baggage counters equal the initial ones plus the committed increments and any change of the foreground's own tool calls. |
| Independent tool replay matches / tool calls replayed | Each tool call of the foreground's committed V, replayed on τ²'s in-memory AirlineTools from the rows it read there, gives the committed reply and the same rows after; count = tool calls checked. |
| Combined concurrency checks | Receipts, no lost updates and tool replay all pass. |
| Foreground DB goals | The foreground committed; XEHM4B and 59XX6W are cancelled with zero net payment; XEHM4B is in business. |

Timing reconciliation per task: E2E = preparation + validation transactions + repair + backoff + other overhead. Model-call time is inside preparation and repair and must not be added again. Rates are calculated from summed counts, not averages of per-task percentages.
