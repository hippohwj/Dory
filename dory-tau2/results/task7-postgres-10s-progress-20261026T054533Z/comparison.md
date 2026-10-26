# Task 7 fixed-concurrency comparison: three Dory implementations

This report is generated from the saved run files of this directory (dory-tau2.json, dory-dbos.json, dory-langgraph.json) and the [manifest](manifest.json); `python -m dory_tau2.task7 report <this directory>` rebuilds it, figures included, without running anything. It follows the metrics, tables and figures of the earlier AoD report (branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z/comparison.md). Metric definitions and aggregation rules are at the end.

Run settings: PostgreSQL 16.11 (Debian 16.11-1.pgdg13+1); SERIALIZABLE; scripted responses; `scripted_delay=10 s`; `reasoning_delay=10 s`; seed 0; 16 background workers plus one foreground worker; arrival jitter 0–50 ms; Dory validates again as long as others commit on the database, fails a step whose result changed though nothing was committed, and stops after 30 s without any commit; workflow deadline 1800 s. The methods ran one after another in this order: dory-tau2, dory-dbos, dory-langgraph, each against a fresh copy of the airline tables.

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

**Figure 2: Successful-task goodput per task type.** Committed tasks of the type divided by the method's whole-experiment window (dory-tau2 114.496 s; dory-dbos 113.988 s; dory-langgraph 113.537 s). Finite-batch rates. [PDF](figures/02_goodput.pdf).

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
| dory-tau2 | Price update | 8 | 8 | 0 | 0/8 (0.00%) |
| dory-tau2 | Baggage update | 8 | 8 | 0 | 0/8 (0.00%) |
| dory-dbos | Foreground | 1 | 1 | 0 | 0/1 (0.00%) |
| dory-dbos | Price update | 8 | 8 | 0 | 0/8 (0.00%) |
| dory-dbos | Baggage update | 8 | 8 | 0 | 0/8 (0.00%) |
| dory-langgraph | Foreground | 1 | 1 | 0 | 0/1 (0.00%) |
| dory-langgraph | Price update | 8 | 8 | 0 | 0/8 (0.00%) |
| dory-langgraph | Baggage update | 8 | 8 | 0 | 0/8 (0.00%) |

| Method | Task type | All-task E2E mean / min / max (s) | Successful-task E2E mean / min / max (s) | Mean time to giveup (s) |
| --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 114.478 / 114.478 / 114.478 | 114.478 / 114.478 / 114.478 | N/A |
| dory-tau2 | Price update | 25.429 / 21.781 / 29.882 | 25.429 / 21.781 / 29.882 | N/A |
| dory-tau2 | Baggage update | 26.086 / 22.122 / 30.762 | 26.086 / 22.122 / 30.762 | N/A |
| dory-dbos | Foreground | 113.970 / 113.970 / 113.970 | 113.970 / 113.970 / 113.970 | N/A |
| dory-dbos | Price update | 25.354 / 21.290 / 30.373 | 25.354 / 21.290 / 30.373 | N/A |
| dory-dbos | Baggage update | 25.233 / 21.667 / 29.404 | 25.233 / 21.667 / 29.404 | N/A |
| dory-langgraph | Foreground | 113.519 / 113.519 / 113.519 | 113.519 / 113.519 / 113.519 | N/A |
| dory-langgraph | Price update | 24.637 / 20.911 / 28.980 | 24.637 / 20.911 / 28.980 | N/A |
| dory-langgraph | Baggage update | 25.285 / 21.414 / 29.890 | 25.285 / 21.414 / 29.890 | N/A |

**Goodput uses two explicit observation windows.** Whole-experiment goodput is the primary measure: all three types share the same denominator within a method, so their goodputs add up. Type-batch goodput describes each type until its own last worker finishes. Both windows include workers that give up.

| Method | Task type | Whole-experiment window (s) | Whole-experiment goodput (tasks/s) | Type-batch window (s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 114.496255 | 0.008734 | 114.496255 | 0.008734 |
| dory-tau2 | Price update | 114.496255 | 0.069871 | 29.912277 | 0.267449 |
| dory-tau2 | Baggage update | 114.496255 | 0.069871 | 30.789618 | 0.259828 |
| dory-dbos | Foreground | 113.987979 | 0.008773 | 113.987979 | 0.008773 |
| dory-dbos | Price update | 113.987979 | 0.070183 | 30.397009 | 0.263184 |
| dory-dbos | Baggage update | 113.987979 | 0.070183 | 29.416713 | 0.271954 |
| dory-langgraph | Foreground | 113.537061 | 0.008808 | 113.537061 | 0.008808 |
| dory-langgraph | Price update | 113.537061 | 0.070462 | 29.028197 | 0.275594 |
| dory-langgraph | Baggage update | 113.537061 | 0.070462 | 29.912806 | 0.267444 |

**Abort rates count validation transactions, while failure rates count logical tasks.** An attempt is one validation transaction V; prepare and repair run outside V and are not attempts. A V ends without committing on a database conflict, after which Dory validates the same memo again, or on a deviation (a replayed step's result changed), after which Dory repairs and validates again. The deviation rollback is Dory's counterpart of the reference's cache-miss rollback.

| Method | Task type | Attempts total / mean per task | Database-conflict abort rate | Deviation rollback rate | Overall attempt-abort rate |
| --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-tau2 | Price update | 64 / 8.000 | 28/64 (43.75%) | 28/64 (43.75%) | 56/64 (87.50%) |
| dory-tau2 | Baggage update | 72 / 9.000 | 36/72 (50.00%) | 28/72 (38.89%) | 64/72 (88.89%) |
| dory-dbos | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-dbos | Price update | 67 / 8.375 | 31/67 (46.27%) | 28/67 (41.79%) | 59/67 (88.06%) |
| dory-dbos | Baggage update | 64 / 8.000 | 28/64 (43.75%) | 28/64 (43.75%) | 56/64 (87.50%) |
| dory-langgraph | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-langgraph | Price update | 55 / 6.875 | 19/55 (34.55%) | 28/55 (50.91%) | 47/55 (85.45%) |
| dory-langgraph | Baggage update | 63 / 7.875 | 27/63 (42.86%) | 28/63 (44.44%) | 55/63 (87.30%) |

**Model-call accounting includes calls from failed validations and repairs.** New calls are the calls actually made, counted where they are made; outputs Dory takes from its memo are not calls. Actual call time is the measured duration of those calls; nominal time is the call counts times the configured delays.

| Method | Task type | Mean new agent calls/task | Mean new user calls/task | Mean new background calls/task | Mean all new calls/task | Mean actual call time/task (s) | Mean nominal simulated-call time/task (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.001 | 110.000 |
| dory-tau2 | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-tau2 | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-dbos | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.001 | 110.000 |
| dory-dbos | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.000 | 20.000 |
| dory-dbos | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-langgraph | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.002 | 110.000 |
| dory-langgraph | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-langgraph | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.016 | 20.000 |

**The aborted-transaction duration comparison reports the cost of rolled-back transactions.** It includes every validation transaction that did not commit, whether the task eventually commits or gives up, and averages over all submitted tasks. It excludes the committed transaction, prepare and repair outside transactions, and backoff.

| Task type | dory-tau2 mean accumulated aborted transactions (s/task) | dory-dbos mean accumulated aborted transactions (s/task) | dory-langgraph mean accumulated aborted transactions (s/task) |
| --- | --- | --- | --- |
| Foreground | 0.000000 | 0.000000 | 0.000000 |
| Price update | 1.360861 | 1.443641 | 1.160083 |
| Baggage update | 1.623781 | 1.403210 | 1.397964 |

**Timing and reuse summaries use all submitted tasks of each type.** Every component is measured from the times of Dory's events: preparation is the first run of the workflow function outside V, validation the sum of all V (committed or not), repair the runs of the function in repair, backoff Dory's waits before validating again after a conflict; other overhead is the rest of the task's E2E.

| Method | Task type | Mean preparation (s) | Mean accumulated validation transactions (s) | Mean accumulated repair (s) | Mean retry backoff (s) | Mean other overhead (s) |
| --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 112.778878 | 0.679463 | 0.000000 | 0.000000 | 1.019714 |
| dory-tau2 | Price update | 20.782002 | 1.589839 | 1.286038 | 0.875000 | 0.896365 |
| dory-tau2 | Baggage update | 20.759232 | 1.861072 | 1.394011 | 1.100000 | 0.971698 |
| dory-dbos | Foreground | 112.878270 | 0.593609 | 0.000000 | 0.000000 | 0.497696 |
| dory-dbos | Price update | 20.691794 | 1.671555 | 1.330173 | 1.100000 | 0.560126 |
| dory-dbos | Baggage update | 20.697239 | 1.638508 | 1.623346 | 0.718750 | 0.554700 |
| dory-langgraph | Foreground | 112.684293 | 0.718475 | 0.000000 | 0.000000 | 0.115984 |
| dory-langgraph | Price update | 20.987414 | 1.385028 | 1.401715 | 0.606250 | 0.256872 |
| dory-langgraph | Baggage update | 21.036096 | 1.639312 | 1.469702 | 0.850000 | 0.289821 |

| Method | Task type | Repairs total / mean per task | Memo reuses total / mean per task | Deviation rollback rate |
| --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-tau2 | Price update | 28 / 3.500 | 184 / 23.000 | 28/64 (43.75%) |
| dory-tau2 | Baggage update | 28 / 3.500 | 200 / 25.000 | 28/72 (38.89%) |
| dory-dbos | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-dbos | Price update | 28 / 3.500 | 190 / 23.750 | 28/67 (41.79%) |
| dory-dbos | Baggage update | 28 / 3.500 | 184 / 23.000 | 28/64 (43.75%) |
| dory-langgraph | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-langgraph | Price update | 28 / 3.500 | 166 / 20.750 | 28/55 (50.91%) |
| dory-langgraph | Baggage update | 28 / 3.500 | 182 / 22.750 | 28/63 (44.44%) |

**The following dory-tau2 tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 114.478 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.001 | 110.000 |
| background-0 | Price update | Committed | 23.510 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-2 | Price update | Committed | 25.709 | 9 | 4 | 4 | 8/9 (88.89%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-4 | Price update | Committed | 24.584 | 7 | 3 | 3 | 6/7 (85.71%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-6 | Price update | Committed | 22.578 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-8 | Price update | Committed | 28.394 | 13 | 6 | 6 | 12/13 (92.31%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-10 | Price update | Committed | 29.882 | 15 | 7 | 7 | 14/15 (93.33%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-12 | Price update | Committed | 26.996 | 11 | 5 | 5 | 10/11 (90.91%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-14 | Price update | Committed | 21.781 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-1 | Baggage update | Committed | 27.801 | 12 | 6 | 5 | 11/12 (91.67%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-3 | Baggage update | Committed | 24.118 | 6 | 3 | 2 | 5/6 (83.33%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-5 | Baggage update | Committed | 25.178 | 8 | 4 | 3 | 7/8 (87.50%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-7 | Baggage update | Committed | 22.122 | 2 | 1 | 0 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-9 | Baggage update | Committed | 30.762 | 16 | 8 | 7 | 15/16 (93.75%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-11 | Baggage update | Committed | 23.050 | 4 | 2 | 1 | 3/4 (75.00%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-13 | Baggage update | Committed | 26.466 | 10 | 5 | 4 | 9/10 (90.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-15 | Baggage update | Committed | 29.191 | 14 | 7 | 6 | 13/14 (92.86%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.778878 | 0.679463 | 0.000000 | 0.000000 | 1.019714 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.657498 | 1.046504 | 0.694962 | 0.200000 | 0.910955 | 2 | 14 | 2/5 (40.00%) |
| background-2 | 20.711535 | 1.774830 | 1.455078 | 0.800000 | 0.967589 | 4 | 26 | 4/9 (44.44%) |
| background-4 | 20.738847 | 1.349293 | 1.051747 | 0.450000 | 0.993959 | 3 | 20 | 3/7 (42.86%) |
| background-6 | 20.665478 | 0.683650 | 0.332689 | 0.050000 | 0.845716 | 1 | 8 | 1/3 (33.33%) |
| background-8 | 20.766457 | 2.519718 | 2.238078 | 1.800000 | 1.070154 | 6 | 38 | 6/13 (46.15%) |
| background-10 | 20.687356 | 3.008654 | 2.662122 | 2.450000 | 1.074148 | 7 | 44 | 7/15 (46.67%) |
| background-12 | 20.805731 | 2.047914 | 1.853628 | 1.250000 | 1.039005 | 5 | 32 | 5/11 (45.45%) |
| background-14 | 21.223117 | 0.288149 | 0.000000 | 0.000000 | 0.269394 | 0 | 2 | 0/1 (0.00%) |
| background-1 | 20.849365 | 2.429072 | 1.913535 | 1.550000 | 1.059276 | 5 | 34 | 5/12 (41.67%) |
| background-3 | 20.655313 | 1.378426 | 0.770155 | 0.350000 | 0.964107 | 2 | 16 | 2/6 (33.33%) |
| background-5 | 20.732932 | 1.563056 | 1.254309 | 0.650000 | 0.978044 | 3 | 22 | 3/8 (37.50%) |
| background-7 | 20.689934 | 0.485255 | 0.000000 | 0.050000 | 0.896632 | 0 | 4 | 0/2 (0.00%) |
| background-9 | 20.792640 | 3.158350 | 2.870579 | 2.850000 | 1.090429 | 7 | 46 | 7/16 (43.75%) |
| background-11 | 20.767506 | 0.863163 | 0.338995 | 0.150000 | 0.929915 | 1 | 10 | 1/4 (25.00%) |
| background-13 | 20.633109 | 2.168625 | 1.560035 | 1.050000 | 1.054108 | 4 | 28 | 4/10 (40.00%) |
| background-15 | 20.953054 | 2.842631 | 2.444480 | 2.150000 | 0.801076 | 6 | 40 | 6/14 (42.86%) |

**The following dory-dbos tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 113.970 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.001 | 110.000 |
| background-0 | Price update | Committed | 25.340 | 9 | 4 | 4 | 8/9 (88.89%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-2 | Price update | Committed | 27.371 | 12 | 6 | 5 | 11/12 (91.67%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-4 | Price update | Committed | 23.167 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-6 | Price update | Committed | 22.200 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-8 | Price update | Committed | 24.249 | 7 | 3 | 3 | 6/7 (85.71%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-10 | Price update | Committed | 21.290 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-12 | Price update | Committed | 30.373 | 16 | 8 | 7 | 15/16 (93.75%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-14 | Price update | Committed | 28.838 | 14 | 7 | 6 | 13/14 (92.86%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-1 | Baggage update | Committed | 22.656 | 4 | 2 | 1 | 3/4 (75.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-3 | Baggage update | Committed | 29.404 | 15 | 7 | 7 | 14/15 (93.33%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-5 | Baggage update | Committed | 24.656 | 7 | 3 | 3 | 6/7 (85.71%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-7 | Baggage update | Committed | 21.667 | 2 | 1 | 0 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-9 | Baggage update | Committed | 26.594 | 10 | 4 | 5 | 9/10 (90.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-11 | Baggage update | Committed | 27.916 | 12 | 5 | 6 | 11/12 (91.67%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-13 | Baggage update | Committed | 25.608 | 9 | 4 | 4 | 8/9 (88.89%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-15 | Baggage update | Committed | 23.359 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.878270 | 0.593609 | 0.000000 | 0.000000 | 0.497696 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.680313 | 1.840510 | 1.479162 | 0.800000 | 0.540402 | 4 | 26 | 4/9 (44.44%) |
| background-2 | 20.764321 | 2.330348 | 1.884958 | 1.800000 | 0.591543 | 5 | 34 | 5/12 (41.67%) |
| background-4 | 20.656251 | 1.062642 | 0.687506 | 0.200000 | 0.560309 | 2 | 14 | 2/5 (40.00%) |
| background-6 | 20.728709 | 0.615803 | 0.333041 | 0.050000 | 0.472880 | 1 | 8 | 1/3 (33.33%) |
| background-8 | 20.740547 | 1.334528 | 1.161683 | 0.450000 | 0.562530 | 3 | 20 | 3/7 (42.86%) |
| background-10 | 20.607772 | 0.266554 | 0.000000 | 0.000000 | 0.415821 | 0 | 2 | 0/1 (0.00%) |
| background-12 | 20.625635 | 3.176090 | 2.758172 | 3.100000 | 0.712977 | 7 | 46 | 7/16 (43.75%) |
| background-14 | 20.730807 | 2.745961 | 2.336864 | 2.400000 | 0.624547 | 6 | 40 | 6/14 (42.86%) |
| background-1 | 20.772704 | 0.885405 | 0.329196 | 0.150000 | 0.518504 | 1 | 10 | 1/4 (25.00%) |
| background-3 | 20.625538 | 2.935526 | 2.841523 | 2.350000 | 0.651818 | 7 | 44 | 7/15 (46.67%) |
| background-5 | 20.747055 | 1.399249 | 1.627676 | 0.350000 | 0.532232 | 3 | 20 | 3/7 (42.86%) |
| background-7 | 20.603564 | 0.576673 | 0.000000 | 0.050000 | 0.436623 | 0 | 4 | 0/2 (0.00%) |
| background-9 | 20.656003 | 2.042000 | 2.606320 | 0.700000 | 0.589930 | 5 | 30 | 5/10 (50.00%) |
| background-11 | 20.700355 | 2.461380 | 2.850004 | 1.300000 | 0.604604 | 6 | 36 | 6/12 (50.00%) |
| background-13 | 20.730231 | 1.841113 | 1.759442 | 0.700000 | 0.576723 | 4 | 26 | 4/9 (44.44%) |
| background-15 | 20.742461 | 0.966716 | 0.972607 | 0.150000 | 0.527168 | 2 | 14 | 2/5 (40.00%) |

**The following dory-langgraph tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 113.519 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.002 | 110.000 |
| background-0 | Price update | Committed | 27.383 | 11 | 4 | 6 | 10/11 (90.91%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-2 | Price update | Committed | 28.980 | 14 | 6 | 7 | 13/14 (92.86%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-4 | Price update | Committed | 23.907 | 6 | 2 | 3 | 5/6 (83.33%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-6 | Price update | Committed | 26.214 | 9 | 3 | 5 | 8/9 (88.89%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-8 | Price update | Committed | 25.026 | 8 | 3 | 4 | 7/8 (87.50%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-10 | Price update | Committed | 21.897 | 2 | 0 | 1 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-12 | Price update | Committed | 22.780 | 4 | 1 | 2 | 3/4 (75.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-14 | Price update | Committed | 20.911 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.003 | 20.000 |
| background-1 | Baggage update | Committed | 23.370 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-3 | Baggage update | Committed | 21.414 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.061 | 20.000 |
| background-5 | Baggage update | Committed | 28.352 | 13 | 6 | 6 | 12/13 (92.31%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-7 | Baggage update | Committed | 24.427 | 6 | 2 | 3 | 5/6 (83.33%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-9 | Baggage update | Committed | 25.606 | 9 | 4 | 4 | 8/9 (88.89%) | 0 / 0 / 2 | 2 | 20.063 | 20.000 |
| background-11 | Baggage update | Committed | 29.890 | 15 | 7 | 7 | 14/15 (93.33%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-13 | Baggage update | Committed | 26.930 | 11 | 5 | 5 | 10/11 (90.91%) | 0 / 0 / 2 | 2 | 20.003 | 20.000 |
| background-15 | Baggage update | Committed | 22.290 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.684293 | 0.718475 | 0.000000 | 0.000000 | 0.115984 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.841378 | 2.201832 | 2.714390 | 1.000000 | 0.625370 | 6 | 34 | 6/11 (54.55%) |
| background-2 | 21.074827 | 2.784191 | 2.715872 | 2.100000 | 0.305373 | 7 | 42 | 7/14 (50.00%) |
| background-4 | 21.076518 | 1.213380 | 1.117881 | 0.300000 | 0.198749 | 3 | 18 | 3/6 (50.00%) |
| background-6 | 21.178890 | 1.852291 | 2.147943 | 0.750000 | 0.284472 | 5 | 28 | 5/9 (55.56%) |
| background-8 | 21.142318 | 1.609871 | 1.446838 | 0.600000 | 0.227376 | 4 | 24 | 4/8 (50.00%) |
| background-10 | 20.949216 | 0.444987 | 0.343494 | 0.000000 | 0.159446 | 1 | 6 | 1/2 (50.00%) |
| background-12 | 20.999680 | 0.763290 | 0.727302 | 0.100000 | 0.189685 | 2 | 12 | 2/4 (50.00%) |
| background-14 | 20.636486 | 0.210381 | 0.000000 | 0.000000 | 0.064507 | 0 | 2 | 0/1 (0.00%) |
| background-1 | 21.256295 | 1.023696 | 0.720561 | 0.200000 | 0.169166 | 2 | 14 | 2/5 (40.00%) |
| background-3 | 20.685858 | 0.328743 | 0.000000 | 0.000000 | 0.399298 | 0 | 2 | 0/1 (0.00%) |
| background-5 | 21.003483 | 2.776984 | 2.480781 | 1.800000 | 0.290807 | 6 | 38 | 6/13 (46.15%) |
| background-7 | 21.164824 | 1.193838 | 1.620650 | 0.250000 | 0.198113 | 3 | 18 | 3/6 (50.00%) |
| background-9 | 20.795316 | 1.756319 | 1.736599 | 0.800000 | 0.517799 | 4 | 26 | 4/9 (44.44%) |
| background-11 | 21.111158 | 3.052356 | 2.957322 | 2.450000 | 0.319250 | 7 | 44 | 7/15 (46.67%) |
| background-13 | 21.099684 | 2.387672 | 1.908755 | 1.250000 | 0.283633 | 5 | 32 | 5/11 (45.45%) |
| background-15 | 21.172147 | 0.594890 | 0.332950 | 0.050000 | 0.140504 | 1 | 8 | 1/3 (33.33%) |

**Correctness is checked independently of performance and task failure rates.** Giveups do not invalidate correctly applied committed increments; they remain visible in the task outcomes above.

| Method | Receipts match commits | No lost counter updates | Independent tool replay matches | Tool calls replayed | Combined concurrency checks | Foreground DB goals |
| --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Pass | Pass | Pass | 6 | Pass | Pass |
| dory-dbos | Pass | Pass | Pass | 6 | Pass | Pass |
| dory-langgraph | Pass | Pass | Pass | 6 | Pass | Pass |

| Method | Business price expected / actual | Baggage count expected / actual |
| --- | --- | --- |
| dory-tau2 | 354 / 354 | 8 / 8 |
| dory-dbos | 354 / 354 | 8 / 8 |
| dory-langgraph | 354 / 354 | 8 / 8 |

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
