# Task 7 fixed-concurrency comparison: three Dory implementations

This report is generated from the saved run files of this directory (dory-tau2.json, dory-dbos.json, dory-langgraph.json) and the [manifest](manifest.json); `python -m dory_tau2.task7 report <this directory>` rebuilds it, figures included, without running anything. It follows the metrics, tables and figures of the earlier AoD report (branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z/comparison.md). Metric definitions and aggregation rules are at the end.

Run settings: PostgreSQL 16.11 (Debian 16.11-1.pgdg13+1); SERIALIZABLE; scripted responses; `scripted_delay=10 s`; `reasoning_delay=10 s`; seed 0; 16 background workers plus one foreground worker; arrival jitter 0–50 ms; Dory: 8 validates maximum per task, and a step that returns another result for the same input 8 times fails the workflow (`max_step_deviations=8`); workflow deadline 1800 s. The methods ran one after another in this order: dory-tau2, dory-dbos, dory-langgraph, each against a fresh copy of the airline tables.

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

**Figure 2: Successful-task goodput per task type.** Committed tasks of the type divided by the method's whole-experiment window (dory-tau2 114.053 s; dory-dbos 113.487 s; dory-langgraph 113.395 s). Finite-batch rates. [PDF](figures/02_goodput.pdf).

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
| dory-tau2 | Price update | 8 | 5 | 3 | 3/8 (37.50%) |
| dory-tau2 | Baggage update | 8 | 4 | 4 | 4/8 (50.00%) |
| dory-dbos | Foreground | 1 | 1 | 0 | 0/1 (0.00%) |
| dory-dbos | Price update | 8 | 4 | 4 | 4/8 (50.00%) |
| dory-dbos | Baggage update | 8 | 4 | 4 | 4/8 (50.00%) |
| dory-langgraph | Foreground | 1 | 1 | 0 | 0/1 (0.00%) |
| dory-langgraph | Price update | 8 | 4 | 4 | 4/8 (50.00%) |
| dory-langgraph | Baggage update | 8 | 5 | 3 | 3/8 (37.50%) |

| Method | Task type | All-task E2E mean / min / max (s) | Successful-task E2E mean / min / max (s) | Mean time to giveup (s) |
| --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 114.035 / 114.035 / 114.035 | 114.035 / 114.035 / 114.035 | N/A |
| dory-tau2 | Price update | 23.920 / 21.658 / 25.284 | 23.391 / 21.658 / 25.284 | 24.802 |
| dory-tau2 | Baggage update | 24.273 / 21.936 / 25.266 | 23.336 / 21.936 / 24.702 | 25.210 |
| dory-dbos | Foreground | 113.468 / 113.468 / 113.468 | 113.468 / 113.468 / 113.468 | N/A |
| dory-dbos | Price update | 23.764 / 21.330 / 24.820 | 22.761 / 21.330 / 24.245 | 24.768 |
| dory-dbos | Baggage update | 23.267 / 21.086 / 24.329 | 22.306 / 21.086 / 23.611 | 24.227 |
| dory-langgraph | Foreground | 113.377 / 113.377 / 113.377 | 113.377 / 113.377 / 113.377 | N/A |
| dory-langgraph | Price update | 23.550 / 20.933 / 24.739 | 22.391 / 20.933 / 24.221 | 24.709 |
| dory-langgraph | Baggage update | 23.374 / 21.197 / 24.747 | 22.853 / 21.197 / 24.747 | 24.244 |

**Goodput uses two explicit observation windows.** Whole-experiment goodput is the primary measure: all three types share the same denominator within a method, so their goodputs add up. Type-batch goodput describes each type until its own last worker finishes. Both windows include workers that give up.

| Method | Task type | Whole-experiment window (s) | Whole-experiment goodput (tasks/s) | Type-batch window (s) | Type-batch goodput (tasks/s) |
| --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 114.053203 | 0.008768 | 114.053203 | 0.008768 |
| dory-tau2 | Price update | 114.053203 | 0.043839 | 25.336220 | 0.197346 |
| dory-tau2 | Baggage update | 114.053203 | 0.035071 | 25.278275 | 0.158239 |
| dory-dbos | Foreground | 113.486661 | 0.008812 | 113.486661 | 0.008812 |
| dory-dbos | Price update | 113.486661 | 0.035246 | 24.844120 | 0.161004 |
| dory-dbos | Baggage update | 113.486661 | 0.035246 | 24.345168 | 0.164304 |
| dory-langgraph | Foreground | 113.395035 | 0.008819 | 113.395035 | 0.008819 |
| dory-langgraph | Price update | 113.395035 | 0.035275 | 24.784203 | 0.161393 |
| dory-langgraph | Baggage update | 113.395035 | 0.044094 | 24.760783 | 0.201932 |

**Abort rates count validation transactions, while failure rates count logical tasks.** An attempt is one validation transaction V; prepare and repair run outside V and are not attempts. A V ends without committing on a database conflict, after which Dory validates the same memo again, or on a deviation (a replayed step's result changed), after which Dory repairs and validates again. The deviation rollback is Dory's counterpart of the reference's cache-miss rollback.

| Method | Task type | Attempts total / mean per task | Database-conflict abort rate | Deviation rollback rate | Overall attempt-abort rate |
| --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-tau2 | Price update | 48 / 6.000 | 21/48 (43.75%) | 22/48 (45.83%) | 43/48 (89.58%) |
| dory-tau2 | Baggage update | 50 / 6.250 | 28/50 (56.00%) | 18/50 (36.00%) | 46/50 (92.00%) |
| dory-dbos | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-dbos | Price update | 52 / 6.500 | 30/52 (57.69%) | 18/52 (34.62%) | 48/52 (92.31%) |
| dory-dbos | Baggage update | 48 / 6.000 | 22/48 (45.83%) | 22/48 (45.83%) | 44/48 (91.67%) |
| dory-langgraph | Foreground | 1 / 1.000 | 0/1 (0.00%) | 0/1 (0.00%) | 0/1 (0.00%) |
| dory-langgraph | Price update | 49 / 6.125 | 27/49 (55.10%) | 18/49 (36.73%) | 45/49 (91.84%) |
| dory-langgraph | Baggage update | 49 / 6.125 | 22/49 (44.90%) | 22/49 (44.90%) | 44/49 (89.80%) |

**Model-call accounting includes calls from failed validations and repairs.** New calls are the calls actually made, counted where they are made; outputs Dory takes from its memo are not calls. Actual call time is the measured duration of those calls; nominal time is the call counts times the configured delays.

| Method | Task type | Mean new agent calls/task | Mean new user calls/task | Mean new background calls/task | Mean all new calls/task | Mean actual call time/task (s) | Mean nominal simulated-call time/task (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.002 | 110.000 |
| dory-tau2 | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.000 | 20.000 |
| dory-tau2 | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.000 | 20.000 |
| dory-dbos | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.001 | 110.000 |
| dory-dbos | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.000 | 20.000 |
| dory-dbos | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.000 | 20.000 |
| dory-langgraph | Foreground | 8.000 | 3.000 | 0.000 | 11.000 | 110.001 | 110.000 |
| dory-langgraph | Price update | 0.000 | 0.000 | 2.000 | 2.000 | 20.001 | 20.000 |
| dory-langgraph | Baggage update | 0.000 | 0.000 | 2.000 | 2.000 | 20.002 | 20.000 |

**The aborted-transaction duration comparison reports the cost of rolled-back transactions.** It includes every validation transaction that did not commit, whether the task eventually commits or gives up, and averages over all submitted tasks. It excludes the committed transaction, prepare and repair outside transactions, and backoff.

| Task type | dory-tau2 mean accumulated aborted transactions (s/task) | dory-dbos mean accumulated aborted transactions (s/task) | dory-langgraph mean accumulated aborted transactions (s/task) |
| --- | --- | --- | --- |
| Foreground | 0.000000 | 0.000000 | 0.000000 |
| Price update | 0.844592 | 1.007627 | 0.998295 |
| Baggage update | 0.953940 | 0.886875 | 0.979491 |

**Timing and reuse summaries use all submitted tasks of each type.** Every component is measured from the times of Dory's events: preparation is the first run of the workflow function outside V, validation the sum of all V (committed or not), repair the runs of the function in repair, backoff Dory's waits before validating again after a conflict; other overhead is the rest of the task's E2E.

| Method | Task type | Mean preparation (s) | Mean accumulated validation transactions (s) | Mean accumulated repair (s) | Mean retry backoff (s) | Mean other overhead (s) |
| --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 112.521177 | 0.556561 | 0.000000 | 0.000000 | 0.957238 |
| dory-tau2 | Price update | 20.930859 | 0.984245 | 0.947565 | 0.450000 | 0.607809 |
| dory-tau2 | Baggage update | 20.844809 | 1.065482 | 1.040253 | 0.612500 | 0.709973 |
| dory-dbos | Foreground | 112.671173 | 0.542809 | 0.000000 | 0.000000 | 0.254362 |
| dory-dbos | Price update | 20.663038 | 1.114524 | 1.025567 | 0.675000 | 0.286093 |
| dory-dbos | Baggage update | 20.657821 | 1.002551 | 0.825841 | 0.487500 | 0.292815 |
| dory-langgraph | Foreground | 112.624504 | 0.634049 | 0.000000 | 0.000000 | 0.118198 |
| dory-langgraph | Price update | 20.652757 | 1.132036 | 0.892896 | 0.731250 | 0.141210 |
| dory-langgraph | Baggage update | 20.676342 | 1.109701 | 1.042982 | 0.393750 | 0.151493 |

| Method | Task type | Repairs total / mean per task | Memo reuses total / mean per task | Deviation rollback rate |
| --- | --- | --- | --- | --- |
| dory-tau2 | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-tau2 | Price update | 19 / 2.375 | 134 / 16.750 | 22/48 (45.83%) |
| dory-tau2 | Baggage update | 18 / 2.250 | 136 / 17.000 | 18/50 (36.00%) |
| dory-dbos | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-dbos | Price update | 18 / 2.250 | 140 / 17.500 | 18/52 (34.62%) |
| dory-dbos | Baggage update | 18 / 2.250 | 132 / 16.500 | 22/48 (45.83%) |
| dory-langgraph | Foreground | 0 / 0.000 | 11 / 11.000 | 0/1 (0.00%) |
| dory-langgraph | Price update | 18 / 2.250 | 134 / 16.750 | 18/49 (36.73%) |
| dory-langgraph | Baggage update | 19 / 2.375 | 136 / 17.000 | 22/49 (44.90%) |

**The following dory-tau2 tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 114.035 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.002 | 110.000 |
| background-0 | Price update | Giveup | 24.767 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-2 | Price update | Committed | 25.284 | 8 | 3 | 4 | 7/8 (87.50%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-4 | Price update | Committed | 24.248 | 7 | 3 | 3 | 6/7 (85.71%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-6 | Price update | Giveup | 24.843 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-8 | Price update | Giveup | 24.796 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-10 | Price update | Committed | 21.658 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-12 | Price update | Committed | 23.301 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-14 | Price update | Committed | 22.466 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-1 | Baggage update | Committed | 23.819 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-3 | Baggage update | Giveup | 25.266 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-5 | Baggage update | Giveup | 25.193 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-7 | Baggage update | Giveup | 25.240 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-9 | Baggage update | Committed | 24.702 | 7 | 3 | 3 | 6/7 (85.71%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-11 | Baggage update | Committed | 22.888 | 4 | 2 | 1 | 3/4 (75.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-13 | Baggage update | Committed | 21.936 | 2 | 1 | 0 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-15 | Baggage update | Giveup | 25.141 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.521177 | 0.556561 | 0.000000 | 0.000000 | 0.957238 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.984576 | 1.195962 | 1.114176 | 0.800000 | 0.672262 | 3 | 22 | 4/8 (50.00%) |
| background-2 | 20.735568 | 1.279774 | 1.928697 | 0.500000 | 0.840048 | 4 | 24 | 4/8 (50.00%) |
| background-4 | 20.863209 | 1.227982 | 1.101980 | 0.450000 | 0.604829 | 3 | 20 | 3/7 (42.86%) |
| background-6 | 20.961800 | 1.173474 | 1.252656 | 0.800000 | 0.655358 | 3 | 22 | 4/8 (50.00%) |
| background-8 | 20.947571 | 1.264324 | 1.131592 | 0.800000 | 0.652699 | 3 | 22 | 4/8 (50.00%) |
| background-10 | 20.791737 | 0.259208 | 0.000000 | 0.000000 | 0.606650 | 0 | 2 | 0/1 (0.00%) |
| background-12 | 20.915228 | 0.858647 | 0.740985 | 0.200000 | 0.586336 | 2 | 14 | 2/5 (40.00%) |
| background-14 | 21.247180 | 0.614587 | 0.310434 | 0.050000 | 0.244294 | 1 | 8 | 1/3 (33.33%) |
| background-1 | 20.992611 | 0.908106 | 1.112224 | 0.150000 | 0.656058 | 2 | 14 | 2/5 (40.00%) |
| background-3 | 20.903152 | 1.329210 | 1.280418 | 1.050000 | 0.703175 | 3 | 22 | 3/8 (37.50%) |
| background-5 | 20.688920 | 1.266321 | 1.317720 | 1.050000 | 0.870245 | 3 | 22 | 3/8 (37.50%) |
| background-7 | 20.939313 | 1.201558 | 1.357430 | 1.050000 | 0.691687 | 3 | 22 | 3/8 (37.50%) |
| background-9 | 20.968112 | 1.152896 | 1.589603 | 0.350000 | 0.641148 | 3 | 20 | 3/7 (42.86%) |
| background-11 | 20.856931 | 0.776553 | 0.483355 | 0.150000 | 0.620800 | 1 | 10 | 1/4 (25.00%) |
| background-13 | 20.785239 | 0.459661 | 0.000000 | 0.050000 | 0.640749 | 0 | 4 | 0/2 (0.00%) |
| background-15 | 20.624197 | 1.429549 | 1.181276 | 1.050000 | 0.855919 | 3 | 22 | 3/8 (37.50%) |

dory-tau2 giveups: background-0: DoryError: BUDGET_EXHAUSTED: attempts; background-3: DoryError: BUDGET_EXHAUSTED: attempts; background-5: DoryError: BUDGET_EXHAUSTED: attempts; background-6: DoryError: BUDGET_EXHAUSTED: attempts; background-7: DoryError: BUDGET_EXHAUSTED: attempts; background-8: DoryError: BUDGET_EXHAUSTED: attempts; background-15: DoryError: BUDGET_EXHAUSTED: attempts.

**The following dory-dbos tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 113.468 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.001 | 110.000 |
| background-0 | Price update | Committed | 24.245 | 8 | 4 | 3 | 7/8 (87.50%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-2 | Price update | Giveup | 24.770 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-4 | Price update | Giveup | 24.749 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-6 | Price update | Giveup | 24.731 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-8 | Price update | Committed | 22.295 | 4 | 2 | 1 | 3/4 (75.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-10 | Price update | Committed | 23.173 | 6 | 3 | 2 | 5/6 (83.33%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-12 | Price update | Giveup | 24.820 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-14 | Price update | Committed | 21.330 | 2 | 1 | 0 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-1 | Baggage update | Committed | 21.086 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-3 | Baggage update | Committed | 23.611 | 7 | 3 | 3 | 6/7 (85.71%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-5 | Baggage update | Giveup | 24.256 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-7 | Baggage update | Giveup | 24.329 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-9 | Baggage update | Committed | 21.824 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-11 | Baggage update | Giveup | 24.179 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-13 | Baggage update | Committed | 22.701 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-15 | Baggage update | Giveup | 24.146 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.671173 | 0.542809 | 0.000000 | 0.000000 | 0.254362 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.613422 | 1.391268 | 1.372693 | 0.650000 | 0.217781 | 3 | 22 | 3/8 (37.50%) |
| background-2 | 20.743456 | 1.312183 | 1.351975 | 1.050000 | 0.312265 | 3 | 22 | 3/8 (37.50%) |
| background-4 | 20.749118 | 1.264802 | 1.362134 | 1.050000 | 0.322936 | 3 | 22 | 3/8 (37.50%) |
| background-6 | 20.685300 | 1.316864 | 1.333389 | 1.050000 | 0.345839 | 3 | 22 | 3/8 (37.50%) |
| background-8 | 20.643558 | 0.759784 | 0.470591 | 0.150000 | 0.271292 | 1 | 10 | 1/4 (25.00%) |
| background-10 | 20.615181 | 1.052868 | 0.894270 | 0.350000 | 0.260656 | 2 | 16 | 2/6 (33.33%) |
| background-12 | 20.676606 | 1.360279 | 1.419487 | 1.050000 | 0.313422 | 3 | 22 | 3/8 (37.50%) |
| background-14 | 20.577666 | 0.458148 | 0.000000 | 0.050000 | 0.244552 | 0 | 4 | 0/2 (0.00%) |
| background-1 | 20.570621 | 0.262543 | 0.000000 | 0.000000 | 0.252457 | 0 | 2 | 0/1 (0.00%) |
| background-3 | 20.679937 | 1.200449 | 1.009058 | 0.450000 | 0.272011 | 3 | 20 | 3/7 (42.86%) |
| background-5 | 20.587951 | 1.313358 | 1.239683 | 0.800000 | 0.315329 | 3 | 22 | 4/8 (50.00%) |
| background-7 | 20.759902 | 1.300053 | 1.138274 | 0.800000 | 0.330641 | 3 | 22 | 4/8 (50.00%) |
| background-9 | 20.611138 | 0.585305 | 0.319474 | 0.050000 | 0.258433 | 1 | 8 | 1/3 (33.33%) |
| background-11 | 20.698478 | 1.274283 | 1.081219 | 0.800000 | 0.324632 | 3 | 22 | 4/8 (50.00%) |
| background-13 | 20.641045 | 0.883261 | 0.703886 | 0.200000 | 0.273274 | 2 | 14 | 2/5 (40.00%) |
| background-15 | 20.713496 | 1.201154 | 1.115136 | 0.800000 | 0.315740 | 3 | 22 | 4/8 (50.00%) |

dory-dbos giveups: background-2: DoryError: BUDGET_EXHAUSTED: attempts; background-4: DoryError: BUDGET_EXHAUSTED: attempts; background-5: DoryError: BUDGET_EXHAUSTED: attempts; background-6: DoryError: BUDGET_EXHAUSTED: attempts; background-7: DoryError: BUDGET_EXHAUSTED: attempts; background-11: DoryError: BUDGET_EXHAUSTED: attempts; background-12: DoryError: BUDGET_EXHAUSTED: attempts; background-15: DoryError: BUDGET_EXHAUSTED: attempts.

**The following dory-langgraph tables retain individual-task outcomes, costs and timing components.** A committed task's E2E includes its failed validations; for a failed task, E2E is its time to giveup.

| Task | Type | Outcome | E2E (s) | Attempts | DB-conflict aborts | Deviation rollbacks | Overall attempt-abort rate | New calls: agent / user / background | All new calls | Actual call time (s) | Nominal simulated-call time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | Foreground | Committed | 113.377 | 1 | 0 | 0 | 0/1 (0.00%) | 8 / 3 / 0 | 11 | 110.001 | 110.000 |
| background-0 | Price update | Giveup | 24.739 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-2 | Price update | Giveup | 24.736 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-4 | Price update | Committed | 21.794 | 3 | 1 | 1 | 2/3 (66.67%) | 0 / 0 / 2 | 2 | 20.007 | 20.000 |
| background-6 | Price update | Giveup | 24.654 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-8 | Price update | Committed | 24.221 | 8 | 4 | 3 | 7/8 (87.50%) | 0 / 0 / 2 | 2 | 20.002 | 20.000 |
| background-10 | Price update | Committed | 22.618 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-12 | Price update | Giveup | 24.706 | 8 | 5 | 3 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-14 | Price update | Committed | 20.933 | 1 | 0 | 0 | 0/1 (0.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-1 | Baggage update | Committed | 21.197 | 2 | 1 | 0 | 1/2 (50.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-3 | Baggage update | Giveup | 24.298 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.003 | 20.000 |
| background-5 | Baggage update | Committed | 21.966 | 4 | 2 | 1 | 3/4 (75.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-7 | Baggage update | Giveup | 24.165 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.010 | 20.000 |
| background-9 | Baggage update | Committed | 22.809 | 5 | 2 | 2 | 4/5 (80.00%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-11 | Baggage update | Committed | 23.544 | 6 | 2 | 3 | 5/6 (83.33%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |
| background-13 | Baggage update | Committed | 24.747 | 8 | 3 | 4 | 7/8 (87.50%) | 0 / 0 / 2 | 2 | 20.001 | 20.000 |
| background-15 | Baggage update | Giveup | 24.267 | 8 | 4 | 4 | 8/8 (100.00%) | 0 / 0 / 2 | 2 | 20.000 | 20.000 |

| Task | Preparation (s) | Accumulated validation transactions (s) | Accumulated repair (s) | Retry backoff (s) | Other overhead (s) | Repairs | Memo reuses | Deviation rollback rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| task7 | 112.624504 | 0.634049 | 0.000000 | 0.000000 | 0.118198 | 0 | 11 | 0/1 (0.00%) |
| background-0 | 20.712640 | 1.439293 | 1.215309 | 1.200000 | 0.171727 | 3 | 22 | 3/8 (37.50%) |
| background-2 | 20.727303 | 1.412790 | 1.209274 | 1.200000 | 0.186927 | 3 | 22 | 3/8 (37.50%) |
| background-4 | 20.642912 | 0.619079 | 0.363951 | 0.050000 | 0.118034 | 1 | 8 | 1/3 (33.33%) |
| background-6 | 20.683406 | 1.385368 | 1.211466 | 1.200000 | 0.173411 | 3 | 22 | 3/8 (37.50%) |
| background-8 | 20.580748 | 1.490091 | 1.216022 | 0.800000 | 0.134242 | 3 | 22 | 3/8 (37.50%) |
| background-10 | 20.663783 | 0.844796 | 0.793894 | 0.200000 | 0.115104 | 2 | 14 | 2/5 (40.00%) |
| background-12 | 20.602902 | 1.596282 | 1.133254 | 1.200000 | 0.174013 | 3 | 22 | 3/8 (37.50%) |
| background-14 | 20.608360 | 0.268586 | 0.000000 | 0.000000 | 0.056220 | 0 | 2 | 0/1 (0.00%) |
| background-1 | 20.577243 | 0.456977 | 0.000000 | 0.050000 | 0.112959 | 0 | 4 | 0/2 (0.00%) |
| background-3 | 20.612585 | 1.546372 | 1.159371 | 0.750000 | 0.229942 | 3 | 22 | 4/8 (50.00%) |
| background-5 | 20.683089 | 0.686138 | 0.330715 | 0.150000 | 0.116201 | 1 | 10 | 1/4 (25.00%) |
| background-7 | 20.645643 | 1.382738 | 1.215966 | 0.750000 | 0.171065 | 3 | 22 | 4/8 (50.00%) |
| background-9 | 20.744608 | 0.886132 | 0.901696 | 0.150000 | 0.126335 | 2 | 14 | 2/5 (40.00%) |
| background-11 | 20.777112 | 1.067982 | 1.418622 | 0.150000 | 0.130580 | 3 | 18 | 3/6 (50.00%) |
| background-13 | 20.727327 | 1.409683 | 2.070634 | 0.400000 | 0.139287 | 4 | 24 | 4/8 (50.00%) |
| background-15 | 20.643127 | 1.441584 | 1.246850 | 0.750000 | 0.185575 | 3 | 22 | 4/8 (50.00%) |

dory-langgraph giveups: background-0: DoryError: BUDGET_EXHAUSTED: attempts; background-2: DoryError: BUDGET_EXHAUSTED: attempts; background-3: DoryError: BUDGET_EXHAUSTED: attempts; background-6: DoryError: BUDGET_EXHAUSTED: attempts; background-7: DoryError: BUDGET_EXHAUSTED: attempts; background-12: DoryError: BUDGET_EXHAUSTED: attempts; background-15: DoryError: BUDGET_EXHAUSTED: attempts.

**Correctness is checked independently of performance and task failure rates.** Giveups do not invalidate correctly applied committed increments; they remain visible in the task outcomes above.

| Method | Receipts match commits | No lost counter updates | Independent tool replay matches | Tool calls replayed | Combined concurrency checks | Foreground DB goals |
| --- | --- | --- | --- | --- | --- | --- |
| dory-tau2 | Pass | Pass | Pass | 6 | Pass | Pass |
| dory-dbos | Pass | Pass | Pass | 6 | Pass | Pass |
| dory-langgraph | Pass | Pass | Pass | 6 | Pass | Pass |

| Method | Business price expected / actual | Baggage count expected / actual |
| --- | --- | --- |
| dory-tau2 | 351 / 351 | 4 / 4 |
| dory-dbos | 350 / 350 | 4 / 4 |
| dory-langgraph | 350 / 350 | 5 / 5 |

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
