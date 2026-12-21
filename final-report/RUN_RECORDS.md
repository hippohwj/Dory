# Run records: settings, results and deliverables

One table per experiment, with the rows of the plan's "run record" (date and commit, command, model, hardware
and its limits, database versions and configuration, parameters, raw results, deliverables). The paper's setup
section is written from these. Commands are run as in [README.md](README.md); directories are under `data/`,
figures and tables under `figures/`. Times are UTC.

## Common to all experiments

| Item | Record |
| --- | --- |
| Commit | The commit that adds this file holds the code the runs used and their results. |
| Program | Every method is an OpenAI Agents SDK program (openai-agents 0.24.0, Python 3.12); Dory is `DoryRunner` with views and handles (dory-c2) and early validation (repair); every line calls the same tools. |
| Model | The LLM replay (`tau-bench/src/premise_bench/replay_model.py`): each call takes one recorded real call of its kind, its answer with the request's own values put in and its latency. The recorded calls: GPT-4o on Azure OpenAI (deployment gpt-4o, served model gpt-4o-2024-11-20, temperature 0), made on 2026-12-19; task 8 replays 500 of them (`tau-bench/results/eval-calibration-gpt-4o/task8-replay.json`), TPC-C 1,099 (`agent-tpcc/results/eval-calibration-gpt-4o/tpcc-replay.json`). No real model call was made in the experiments. Token cost: the tokens of the real calls replayed, at GPT-4o's list price of 2026-12-19 ($2.50, $1.25 cached, $10 a million input, cached input and output tokens). |
| Machine A | Azure Standard_D8s_v4, Intel Xeon Platinum 8272CL, 8 vCPU, 32 GB; the client and the databases on the same machine, the databases in containers. |
| Machine B | Azure Standard_D8s_v4, Intel Xeon Platinum 8370C, 8 vCPU, 32 GB; the same layout. The two machines were compared with the same runs first (`machine-comparison/`). |
| PostgreSQL | 16.11; shared_buffers 160 MB, max_connections 200; every business transaction SERIALIZABLE (the methods set it). |
| SQL Server | 2022 (16.0.4325.4), recovery model SIMPLE. Long-2PL: disk-based tables, lock-based SERIALIZABLE, task 8's seat rows read under update locks. Long-OCC and Long-OCC + Cache: memory-optimized tables read `WITH (SERIALIZABLE)` through views. |
| Latency | A task's latency counts from its arrival and includes waits and retries; a task that timed out counts as its deadline. |
| Metrics | Each point's throughput, mean, P95 and P99 latency and success rate are in the result set's lines and in the CSVs under `figures/`; E1 and E3's CSVs add model calls, tokens and dollars per succeeded task and the inference / other split. |

## E1: Figure 6 and Table 3, task 8

| Item | Record |
| --- | --- |
| Date | 2026-12-20, 06:39 to 08:42; the 128 a minute point 13:17 to 13:28; (c)(d) at 64 a minute 2026-12-21, 09:47 to 10:40; machine B |
| Command | `results/eval-task8-run.sh SET e1-rate-R` (R = 2, 4, 8, 16, 32, 64, 128); `results/eval-task8-run.sh SET e1-skew-64`; `RATE=32 results/eval-task8-run.sh SET e1-skew` (not drawn) |
| Model | The LLM replay of task 8's calls |
| Hardware limits | PostgreSQL's container 8 CPUs and 4 GB; SQL Server's 8 CPUs and 16 GB |
| Databases | PostgreSQL (Plain, Long-SSI, Dory); SQL Server disk-based (Long-2PL) and memory-optimized (Long-OCC, Long-OCC + Cache); full durability |
| Parameters | Open loop at a fixed rate, at most 48 requests in flight. (a)(b): 2, 4, 8, 16, 32, 64 and 128 requests a minute at h = 0.9; (c)(d): h = 0, 0.25, 0.5, 0.75, 0.9 and 1 at 64 a minute, where h = 0.9 is (a)(b)'s run at 64. A point's requests arrive for about 2 minutes, at least 10 and at most 160, the fixtures (10, 10, 20, 35, 65, 130 and 160 requests by rate, so 128 a minute arrives in 75 s; 130 a skew point), all measured. Deadline 100 s from the arrival, seed 0, one run a point. PostgreSQL's runs went beside SQL Server's. (c)(d) were first run at 32 a minute (65 requests a point); those runs are kept and not drawn. PostgreSQL's `max_connections` was 600 in the 30 runs at 64 a minute of 2026-12-21, 200 in the others, whose requests never waited for a connection either way. |
| Raw results | `eval-e1-rate-{pg,2pl,occ}` (42 runs), `eval-e1-skew-64-{pg,2pl,occ}` (30), `eval-e1-skew-{pg,2pl,occ}` (36, at 32 a minute, not drawn); all valid |
| Deliverables | `scaling.pdf`, `table3-booking-cost.tex`, `e1-scaling.csv`, `table3-booking-cost.csv` |

## E1 above 128 a minute: Figure 6 (a)(b), task 8

| Item | Record |
| --- | --- |
| Date | Plain 2026-12-20, 19:07 to 19:38; Dory 2026-12-21, 02:50 to 03:01; the four long transactions 2026-12-21, 05:10 to 05:43; machine B |
| Command | `results/eval-task8-run.sh SET e1-high-R` (R = 256 and 512; Plain and Dory also 128 and 1024); on pg Dory's runs with `METHODS=dory-c2` and Long-SSI's with `METHODS=long-ssi` |
| Model | The LLM replay of task 8's calls |
| Hardware limits | As E1; PostgreSQL's `max_connections` 600 (200 in E1) |
| Databases | As E1, each in a database of its own with 1,024 request fixtures (2,128 economy seats a date; E1 has 160 fixtures and 400 seats) |
| Parameters | As E1's (a)(b), h = 0.9, but up to 256 requests in flight (48 in E1) and the client's open-file limit raised to 65,536 (1,024 by default): 515 requests at 256 a minute, 1,020 at 512 and at 1024, all measured; 128 a minute sends E1's 160 requests in 75 s as a check against `eval-e1-rate-pg` (107.2 a minute for both methods in both). A Dory request's workflow is cancelled at the request's deadline, 100 s from its arrival, and a request whose deadline passed while it waited for its turn starts none. One run at a time. The client process used 1.2 to 1.4 cores under Dory and 0.4 to 1.1 on average under the long transactions, whose model calls ended at most 0.08 s late on average. |
| Raw results | `eval-e1-high-pg` (10 runs), `eval-e1-high-2pl` (2) and `eval-e1-high-occ` (4); Plain's run at 1024 a minute is invalid (227 of 1,020 timed out, 16 of them after their booking had committed), the other 15 are valid |
| Deliverables | `scaling.pdf` (a)(b) at 256 a minute, `e1-scaling.csv`; 512 is not drawn |

## E3: Figure 6 and Table 3, TPC-C

| Item | Record |
| --- | --- |
| Date | 2026-12-20, 15:15 to 17:19; 64 a minute again (r2, r3) 2026-12-21, 03:57 to 04:30; machine B |
| Command | `REP=1 openai_agents/eval_run.sh SET e3`; `E3_RATES="64/min" REP=R openai_agents/eval_run.sh SET e3` (R = 2, 3); `REP=1 openai_agents/eval_run.sh SET e3-wN` (N = 1, 2, 4, 8, 16); `SKEWNESS=S REP=1 openai_agents/eval_run.sh SET e3-w1` (S = 0.5, 1, 2) |
| Model | The LLM replay of the TPC-C agent's calls |
| Hardware limits | The database containers' CPUs not limited (8), 16 GB each |
| Databases | PostgreSQL (Plain, Long-SSI, Dory); SQL Server disk-based (Long-2PL) and memory-optimized (Long-OCC, Long-OCC + Cache); commits that do not wait for the log's flush on the run database (synchronous_commit off, DELAYED_DURABILITY FORCED); the database is restored from a template before every run |
| Parameters | Open loop, at most 48 requests in flight. A request's district and customer follow a Zipf distribution of skewness s over the (warehouse, district) pairs and the district's customers; at one warehouse and s = 1.5 the hottest district gets 50% of the requests (41% at 16 warehouses). (a)(b): one warehouse, s = 1.5, 2, 4, 8, 16, 32 and 64 requests a minute; (c)(d): one warehouse, 32 a minute, s = 0.5, 1, 1.5 and 2; warehouses figure: 1, 2, 4, 8 and 16 warehouses at 32 a minute, s = 1.5. A point's requests arrive for 2 minutes, at least 10. Deadline 100 s from the arrival. Seed 42 and one run a point, but three at 64 a minute (seeds 42, 43 and 44; the figure draws their mean, with bars from the lowest to the highest): 96 runs, every planned request sent, every call replayed. r1's PostgreSQL runs went beside SQL Server's, those of r2 and r3 one at a time. In r2 and r3 a Dory run is cancelled at its request's deadline; in r1 it ended at its first step after its own deadline, 100.1 to 115.5 s after the arrival. Either way the request counts as timed out and its latency as 100 s. |
| Raw results | `eval-e3-s1.5-{pg,2pl,occ}-r1`, `-r2` and `-r3` (64 a minute only); `repeat-eval-e3-s1.5-pg-dory64-r1`, Dory at 64 a minute once more with r1's requests, alone (115 of 128 succeeded; r1 99, r2 and r3 128), in no figure; `eval-e3-w1-s{0.5,1,1.5,2}-{pg,2pl,occ}-r1`; `eval-e3-w{1,2,4,8,16}-s1.5-{pg,2pl,occ}-r1`. The skewness 0 sets of 2026-12-20 06:39 to 08:45 (and Dory at 64 a minute run again alone) are kept as `superseded-skew0-*`, with their figure and tables as `figures/superseded-skew0-*`. |
| Deliverables | `scaling-tpcc.pdf`, `scaling-tpcc-warehouses.pdf`, `table3-tpcc-cost.tex`, `e3-scaling-tpcc.csv`, `table3-tpcc-cost.csv` |

## E5: Figure 7a

| Item | Record |
| --- | --- |
| Date | 2026-12-19, started 20:08 (pg), 20:31 (2pl), 21:34 (occ), machine A |
| Command | `results/eval-task8-run.sh SET e5` |
| Model | No replay: every call takes a fixed delay d and gets task 8's scripted answer |
| Hardware limits | As E1 |
| Databases | As E1 |
| Parameters | Closed loop, 30 workers with 3 requests each, h = 0.9, d = 0.25, 0.5, 1, 2, 4, 5 and 8 s, deadline 5400 s, seed 0, one run a point; every request booked |
| Raw results | `eval-e5-{pg,2pl,occ}` |
| Deliverables | `sensitivity.pdf` (panel a), `e5-e6-sensitivity.csv` |

## E6: Figure 7c

| Item | Record |
| --- | --- |
| Date | Started 2026-12-19 22:50 (pg), 2026-12-20 00:31 (2pl), 00:50 (occ), machine A |
| Command | `results/eval-task8-run.sh SET e6` |
| Model | The latencies of the recorded GPT-4o calls (`history-from-task8.json`: task 8's calls, each review of a reservation drawn from the calls that pick a reservation); answers scripted |
| Hardware limits | As E1 |
| Databases | As E1 |
| Parameters | Closed loop, 16 workers with 3 requests each, h = 0.9, K = 1, 3, 5 and 7 earlier reservations (N = 4, 6, 8 and 10 calls without retries), deadline 5400 s, seed 0, one run a point; every request booked |
| Raw results | `eval-e6-{pg,2pl,occ}` |
| Deliverables | `sensitivity.pdf` (panel c), `e5-e6-sensitivity.csv` |

## E8: Figure 9, task 8

| Item | Record |
| --- | --- |
| Date | 2026-12-20, 07:10 to 10:55, machine A |
| Command | `results/eval-task8-run.sh SET e8-P` (P = A1, A2, A3, T1, T3), `e8-agents-R` (R = 2, 4, 6), `e8-oltp`; Dory (2PL) as in the README |
| Model | The LLM replay of task 8's calls |
| Hardware limits | As E1 |
| Databases | As E1, with commits that do not wait for the log's flush on the run database; Long-OCC's OLTP transactions are natively compiled procedures; Dory (2PL) runs on Long-2PL's database with Change Tracking off |
| Parameters | Both loads open loop at fixed rates, h = 0.8, no price change (seat_hold 50%, ops_retime 50%). A1, A2, A3: 4 requests a minute beside 500, 700 and 900 OLTP transactions a second; T1, T3: 2 and 6 a minute beside 700. Requests arrive for 150 s at 4 and 6 a minute and 300 s at 2 (10, 10 and 15 requests), the OLTP transactions for the same time, all measured. Deadline 100 s, seed 0, one run a point. Each load alone: the requests at 2, 4 and 6 a minute; the OLTP transactions at 500, 700 and 900 a second, 150 s each. |
| Raw results | `eval-e8-{pg,2pl,occ}`, `eval-e8-2pl-dory`; alone: `eval-e8-agents-{pg,2pl,occ}`, `eval-e8-agents-2pl-dory`, `eval-e8-oltp-{pg,2pl,occ}` |
| Deliverables | `hybrid-panels.pdf`, `e8-hybrid.csv` |

## E10: Figure 9, TPC-C

| Item | Record |
| --- | --- |
| Date | 2026-12-20, 17:19 to 18:37 (both loads together and the requests alone), machine B; the OLTP transactions alone 08:51 to 09:31 (2pl) and 12:13 to 13:18 (pg, occ), machine B, at skewness 0, which their load does not use |
| Command | `REP=1 openai_agents/eval_run.sh SET e10-P` (P = A1, A2, A3, T1, T3), `e10-agents`, `e10-oltp` |
| Model | The LLM replay of the TPC-C agent's calls |
| Hardware limits | As E3 |
| Databases | As E3 |
| Parameters | One warehouse, the requests at skewness 1.5 (as E3), the OLTP load not skewed by it; both loads open loop; the OLTP load is go-tpc's standard TPC-C mix (32 threads, a 1 s transaction timeout). A1, A2, A3: 4 requests a minute beside 100, 200 and 300 OLTP transactions a second; T1, T3: 2 and 6 a minute beside 200. Requests arrive for 150 s at 4 a minute, 300 s at 2 and 120 s at 6, the OLTP transactions for the same time. Deadline 100 s, seed 42, one run a point. Each load alone: the requests at 2, 4 and 6 a minute; the OLTP transactions at 100, 200, 300 and 400 a second, 150 s each. |
| Raw results | `eval-e10-s1.5-{pg,2pl,occ}-r1` (30 runs); alone: `eval-e10-agents-s1.5-{pg,2pl,occ}-r1` (18), `eval-e10-oltp-{pg,2pl,occ}-r1` (12). Every planned request was sent and every model call replayed. The skewness 0 sets of both loads together and of the requests alone are kept as `superseded-skew0-eval-e10-*` (figure and CSV as `figures/superseded-skew0-*`), the first runs of five sets on machine A as `superseded-machine-a-eval-e10-*`; neither is used. |
| Deliverables | `hybrid-panels-tpcc.pdf`, `e10-hybrid-tpcc.csv` |

## Differences from the plan

- The LLM replay instead of live GPT-4o calls: no real model call during the experiments. E5 keeps a fixed
  delay; E6 replays latencies only.
- Shorter windows: about 2 minutes a point in E1 and E3, 150 to 300 s in E8 and E10.
- One run a point (the plan asks for at least three in E3), but three at E3's 64 a minute, where the runs differ:
  Dory's 128 requests all succeed in two runs and 99 do in the third (r1). r1 differs in two ways: its requests go
  to the hottest district most (69 of 128, against 60 and 64), and it ran beside SQL Server's runs. The same
  requests alone gave 115, so both may count.
- The arrival rates stop at 128 a minute in E1 (160 requests, all the fixtures) and at 64 in E3. Above 128
  (task 8 only) the six lines run at 256 and 512 a minute on an enlarged setup (E1 above 128 a minute), and the
  figure ends at 256. Plain shows no knee up to 512. Dory falls to 51 and 20 bookings a minute at 256 and 512;
  the long transactions make 14 to 22 there, so at 512, which is not drawn, Dory does no better than they do.
- TPC-C runs at Zipf skewness 1.5 (the requests' districts and customers), at one warehouse in E3 (a)(b) and E10.
  E3 (c)(d) vary that skewness at one warehouse; the plan's warehouse panels, at skewness 1.5, are a figure of
  their own (`scaling-tpcc-warehouses.pdf`).
- E8's databases have all 8 CPUs, and Long-OCC's OLTP transactions are natively compiled procedures.
- Lines added: Long-OCC + Cache in Figures 6, 7 and 9; Dory (2PL) in Figure 9 (task 8), where Dory on PostgreSQL is called Dory (PG), in both versions of Figure 9.
- Not run: Table 4 (E4), Figure 7b (its measured calls are the paper's), Figure 8 (E7), and E1's comparison on
  the same database.
