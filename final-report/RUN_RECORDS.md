# Run records: settings, results and deliverables

One table per experiment, with the rows of the plan's "run record" (date and commit, command, model, hardware
and its limits, database versions and configuration, parameters, raw results, deliverables). The paper's setup
section is written from these. Commands are the scripts in `scripts/` (see [README.md](README.md)); directories are under `data/`,
figures and tables under `figures/`; `config/runs.csv` has the settings of every run. Times are UTC.

[Experiment Reproduction](../EXPERIMENT_REPRODUCTION.md) has the commands in a short form, which gives every point its
final settings at once. The tables below have the commands as they were run, some of them in steps: a first pass with a 100 s deadline, say, and then
the points where a request took that long again with 300 s. A run made in a directory of its own (`OUT`) was put into
its experiment's set afterwards, so `data/` has one directory for each, with the name that the
command there gives it. `config/runs.csv` has each run's deadline; a TPC-C run made again with the same seed is `<run>-again<N>`.

## Common to all experiments

| Item | Record |
| --- | --- |
| Commit | 5776965 holds the code of the runs of every method but Dory, with three exceptions. Figure 6 (c)(d)'s TPC-C version ran with 144f133, which has the LLM replay's rules for more than one warehouse; at one warehouse the replay gives the same answers with them and without. E10's runs on PostgreSQL with OLTP transactions used the code of 5776965 with go-tpc at SERIALIZABLE and up to 3 retries (`Postgres.run_options` in `agent-tpcc/openai_agents/cross.py`, commit 925b0e8). E10's runs of 2026-12-27 used 8219bc5, which changes nothing in these methods. The runs with a 300 s deadline in Figure 6 used 34dee86 in task 8, in TPC-C 1ca8968 for Dory's three and, for the long transactions', 148d327 with the changes that give Long-OCC + Cache dory-c2's tools and the long transactions task 8's waits (`agent-tpcc/openai_agents/tpcc_agents.py`; the tables of E3). E10's at seven points a line used 148d327, with those tools for Long-OCC + Cache, and Dory's there 863de5c with dory-core of 506c15a. Dory's other runs used 16b4851, some of them 31edb44 or 1ca8968 (next section), E10's 24 on the disk-based tables 30bc72e, and its 24 on PostgreSQL 69ca4a4 (E10's table). E8's 16 runs of Plain and of Dory on PostgreSQL beside the OLTP transactions used 69ca4a4 too (E8's table), and so did the 24 runs at 32 and 64 requests a minute beside the OLTP transactions (the table after E10's). |
| Program | Every method is an OpenAI Agents SDK program (openai-agents 0.24.0, Python 3.12); Dory is `DoryRunner` with views and handles (dory-c2) and early validation (repair); in task 8 every line calls the same tools (dory-c2's), but for E7's, whose first three configurations have the plain tools and whose last two dory-c2a's (views, no handles); in TPC-C Dory uses dory-c2's tools, and so does Long-OCC + Cache in Figure 6 and in the seven-point Figure 9, whose calls bind the same handles; the other lines, and Long-OCC + Cache in Figure 9 with eight points, use the original ones. |
| Model | The LLM replay (`tau-bench/src/premise_bench/replay_model.py`): each call takes one recorded real call of its kind, its answer with the request's own values put in and its latency. The recorded calls: GPT-4o on Azure OpenAI (deployment gpt-4o, served model gpt-4o-2024-11-20, temperature 0), made on 2026-12-19 (TPC-C's with views and handles 2026-12-21); task 8 replays 500 of them (`tau-bench/results/eval-calibration-gpt-4o/task8-replay.json`), TPC-C 1,011 (`agent-tpcc/results/eval-calibration-gpt-4o/tpcc-replay.json`). No real model call was made in the experiments, but for the six runs of "E1 on the real GPT-4o" below. How to use it: [LLM_REPLAY.md](LLM_REPLAY.md). Token cost: the tokens of the real calls replayed, at GPT-4o's list price of 2026-12-19 ($2.50, $1.25 cached, $10 a million input, cached input and output tokens). |
| Machine A | Azure Standard_D8s_v4, Intel Xeon Platinum 8272CL, 8 vCPU, 32 GB; the client and the databases on the same machine, the databases in containers. |
| Machine B | Azure Standard_D8s_v4, Intel Xeon Platinum 8370C, 8 vCPU, 32 GB; the same layout. The two machines were compared with the same runs first. |
| PostgreSQL | 16.11; shared_buffers 128 MB, max_connections 200 unless an experiment's table says otherwise; every business transaction SERIALIZABLE, the OLTP load's too, except in TPC-C, where Plain's tools run at the database's default, READ COMMITTED. |
| SQL Server | 2022 (16.0.4325.4), recovery model SIMPLE. Long-2PL: disk-based tables, lock-based SERIALIZABLE, task 8's seat rows read under update locks. Long-OCC and Long-OCC + Cache: memory-optimized tables read `WITH (SERIALIZABLE)` through views. |
| Client | One Python process sends all requests of a point, in threads, on the databases' machine, in every experiment. Its CPU is part of what a method costs: the agent program, and for Dory also the re-execution of transactions in prepare and validate, run there. |
| Latency | A task's latency counts from its arrival and includes waits and retries; a request that timed out counts as its deadline in TPC-C, and with the time until it really ended in task 8. |
| Metrics | Each point's throughput, mean, P95 and P99 latency and success rate are in the result set's lines and in the CSVs under `figures/`; E1 and E3's CSVs add model calls, tokens and dollars per succeeded task and the inference / other split. |

## Dory's runs of 2026-12-25 and 26

Every run of Dory in `data/` is of these two days, but E10's on PostgreSQL and on SQL Server's disk-based tables, and E8's on PostgreSQL beside the OLTP transactions, which were made again on 2026-12-27 (E10's and E8's tables), and those at 32 and 64 requests a minute beside the OLTP transactions, which are of 2026-12-27 (the table after E10's), and E5's, E6's and E8's at seven points a line, which are of 2026-12-28, and E7's, which are of 2026-12-28 and 30 (their tables), and E3's at 128 a minute on PostgreSQL and on the memory-optimized tables, and E3's at s = 2.5 with 8 warehouses, which are of 2026-12-29 (their table), and E10's at seven points a line, which are of 2026-12-30 (its table). The table is about the runs of 2026-12-25. Seventeen runs are of 2026-12-26, with later commits: E3's on SQL Server's disk-based tables (8 runs, 31edb44) and E10's on the memory-optimized tables (9, 1ca8968).

| Item | Record |
| --- | --- |
| Commit | 16b4851: `dory-core` and `dory-openai-agents` rebuilt on Algorithm 1 of the paper, with `skip_unchanged_run` (`dory-core/README.md`) |
| Settings | K = 1,000,000, `repair_mode` selective_reuse, `early_validation` repair, `skip_read_only` and `skip_unchanged_run` on |
| Commands | The experiments' own, below, with Dory's method alone |
| Machines and dates (UTC) | Machine B: E1 09:31 to 10:43, E3 10:43 to 11:13, E7 11:13 to 14:32, and on SQL Server E1 at h = 1, 17:34 to 17:39, and E3 on the memory-optimized tables, 17:54 to 18:09. Machine A: E6 09:48 to 09:52, Dory-Full-History 09:52 to 11:13, E8 11:13 to 12:26, E10 12:26 to 14:11 |
| Runs | 183, all valid: E1 28, E3 15, E6 4, Dory-Full-History 11, E7 67, E8 22, E10 36. E10's points beside the OLTP transactions were run three times each, with the same seed: go-tpc draws its hot items and customers anew at each start, and a request that needs one of them repairs far more often. One run at a time on each machine |
| Replaced | Dory's runs before these are in commit d3299aa, in the sets of the same names under `final-report/data`. E5's, E6's and E7's of these days were themselves replaced on 2026-12-28 (their tables and the last section) |

## E1: Figure 6 and Table 3, task 8

| Item | Record |
| --- | --- |
| Date | 2026-12-20, 06:44 to 07:36; the 128 a minute point 13:17 to 13:21; (c)(d) at 64 a minute 2026-12-21, 09:47 to 10:29; Dory 2026-12-25; machine B |
| Command | `eval-task8-run.sh SET e1-rate-R` (R = 2, 4, 8, 16, 32, 64, 128); `eval-task8-run.sh SET e1-skew-64` |
| Model | The LLM replay of task 8's calls |
| Hardware limits | PostgreSQL's container 8 CPUs and 4 GB; SQL Server's 8 CPUs and 16 GB |
| Databases | PostgreSQL (Plain, Long-SSI, Dory); SQL Server disk-based (Long-2PL) and memory-optimized (Long-OCC, Long-OCC + Cache); full durability |
| Parameters | Open loop at a fixed rate, at most 48 requests in flight. (a)(b): 4, 8, 16, 32, 64 and 128 requests a minute at h = 0.9, and Dory at 2 for the Dory backends figure; (c)(d): h = 0, 0.25, 0.5, 0.75, 0.9 and 1 at 64 a minute, where h = 0.9 is (a)(b)'s run at 64. A point's requests arrive for about 2 minutes, at least 10 and at most 160, the fixtures (10, 10, 20, 35, 65, 130 and 160 requests by rate, so 128 a minute arrives in 75 s; 130 a skew point), all measured. Deadline 100 s from the arrival, seed 0, one run a point. The points where a request took that long are in the next table, with a 300 s deadline; in the others the deadline changes nothing. PostgreSQL's runs went beside SQL Server's. PostgreSQL's `max_connections` was 600 in the runs of 2026-12-21, 200 in the others, whose requests never waited for a connection either way. |
| Raw results | `eval-e1-rate-{pg,2pl,occ}` (21 runs with this deadline), `eval-e1-skew-64-{pg,2pl,occ}` (16); all valid, no request timed out |
| Deliverables | `scaling.pdf`, `table3-booking-cost.tex`, `e1-scaling.csv`, `table3-booking-cost.csv`; `success-rate.pdf` (panels a, b), `success-rate.csv` |

## E1 again: the 300 s deadline, and Dory on each database

| Item | Record |
| --- | --- |
| Date | The 300 s deadline: 2026-12-28, 17:24 to 17:39, and 2026-12-29, 06:59 to 07:29 and 12:38 to 15:40, commit 34dee86. Dory on each database: 2026-12-25. Machine B |
| Command | `METHODS=M POLICIES=hotspot:H DEADLINE=300 TASK8_MAX_WORKERS=256 eval-task8-run.sh SET P` with `OUT` naming the directory (M = long-ssi or long-cache; P = `e1-rate-R` up to 32 a minute, `e1-wide-64`, `e1-wide-128`); `eval-task8-run.sh SET e1-dory-R` (R = 2 to 128) and `e1-dory-h1`, SET 2pl and occ |
| Model | The LLM replay of task 8's calls |
| Hardware limits | As E1; PostgreSQL's `max_connections` 1200 |
| Databases | As E1. Dory (2PL) runs on Long-2PL's database, Dory (OCC) on Long-OCC's |
| Parameters | The 300 s deadline: as E1, with that deadline and up to 256 requests in flight, more than a point has, so none waits its turn: every point of the long transactions where a request had taken 100 s. (a)(b): Long-SSI and Long-OCC from 8 a minute on, Long-2PL and Long-OCC + Cache from 32 on; (c)(d): Long-SSI and Long-OCC from h = 0.25 on, the other two from 0.5 on. One run a point, but three for Long-2PL and Long-OCC at 64 a minute and h = 0.9, with the same seed and requests; one run at a time. Dory (2PL) and Dory (OCC), with a 100 s deadline: every rate of (a)(b), and h = 1 with 64 a minute, where every request wants one date |
| Raw results | With the 300 s deadline: `eval-e1-rate-{pg,2pl,occ}` (20 runs), `eval-e1-skew-64-{pg,2pl,occ}` (14). Dory on each database: `eval-e1-dory-{2pl,occ}` (14), `eval-e1-dory-h1-{2pl,occ}` (2); all valid |
| Timed out | (a)(b), of 65, 130 and 160 requests at 32, 64 and 128 a minute: Long-SSI 20, 70 and 103; Long-2PL 0, 69.3 (mean) and 112; Long-OCC 18, 67.7 (mean) and 102; Long-OCC + Cache 0, 2 and 36. (c)(d), of 130 at h = 0.5, 0.75 and 1: Long-SSI 31, 49 and 88; Long-2PL 19, 47 and 64; Long-OCC 27, 48 and 85; Long-OCC + Cache 0, 0 and 3. None elsewhere |
| Three runs of a point | At 64 a minute and h = 0.9 Long-OCC booked 63, 62 and 62 of 130 requests (mean 62.3) and Long-2PL 59, 60 and 63 (60.7): the same within the error. The mean latency was 207.7 s (206.8 to 208.5) and 232.2 s (229.3 to 234.7); for the 18 requests of other dates 12.5 and 132.2 s, about two thirds of the difference. The hot date got a booking every 9.3 and 9.4 s. A booked request took 165.5 model calls on Long-OCC and 12.2 on Long-2PL. Long-2PL had 47, 47 and 75 deadlocks (3 at h = 1). The runs have the same requests, so they show how much a run varies, not other requests |
| Deliverables | `scaling.pdf`, `e1-scaling.csv`; `backends.pdf`, `e1-backends.csv`; `backends-db.pdf`, `e1-backends-db.csv` (the same runs without the model's time) |

## E1 on the real GPT-4o: one point of Figure 6 (a)(b)

| Item | Record |
| --- | --- |
| Date | 2026-12-30, 04:12 to 04:44; machine A |
| Command | `METHODS=M eval-task8-run.sh SET real-32`, one method at a time: plain, dory-c2 (pg), long-ssi (2pl), long-cache (occ), long-ssi (pg), long-ssi (occ) |
| Model | gpt-4o-2024-11-20 on Azure OpenAI, temperature 0, as in the recorded calls of the LLM replay; no replay |
| Hardware limits, databases | As E1 |
| Parameters | 32 requests a minute, h = 0.9, 65 requests, deadline 300 s, up to 256 requests in flight, seed 0, one run a method: the same requests as Figure 6's runs of the point |
| Raw results | `eval-real-32-{pg-plain,pg-long-ssi,2pl-long-ssi,occ-long-ssi,occ-long-cache,pg-dory-c2}` (6 runs, all valid); `calls.csv` has each model call's latency and tokens |
| Calls | 10,466, 51.7 million tokens, $74.37 at the list price with the discount for cached input: Plain 325, Long-SSI 4,508, Long-2PL 361, Long-OCC 4,622, Long-OCC + Cache 325, Dory 325. None was retried and no answer was wrong. The deadline cut 12 calls of Long-SSI and 10 of Long-OCC, whose tokens are unknown and not counted. Before the runs 60 calls ($0.43) checked the set-up |
| Latency | A call took 2.42 s on average in Plain's run, 2.11 in Long-SSI's, 2.05 in Long-2PL's, 2.04 in Long-OCC's, 2.24 in Long-OCC + Cache's and 2.08 in Dory's; the recorded calls 2.44. The P95 of a call was 3.65, 3.10, 2.79, 2.86, 3.26 and 2.92 s, in the same order, against 3.96 to 4.05 s in the replay's runs: 0.2 to 1.2% of the real calls took over 4 s, 4.6 to 5.7% of the replayed ones (`eval-real-32-replay-calls.csv` has those calls). The runs came one after the other, so the methods met the model at different speeds, and their latencies differ from the LLM replay's accordingly. The time to open connections to the model, 0.08 to 0.17 s a request, was measured and is taken out |
| Deliverables | `real-gpt-4o.pdf`, `real-gpt-4o.csv` (both models); `real-gpt-4o-latency.pdf`, `real-gpt-4o-latency.csv` (the latency of one call, of the six runs together and step by step: 10,444 real calls, mean 2.09 s, P95 3.04 s; 9,908 replayed, 2.44 and 4.04 s) |

## E3: Figure 6 and Table 3, TPC-C

| Item | Record |
| --- | --- |
| Date | (a)(b): 2026-12-21, 13:03 to 14:45 (Plain at 64 and 128 a minute) and 2026-12-22, 03:19 to 04:01 (the others). (c)(d): 2026-12-24, 16:26 to 17:31. Dory 2026-12-25; 2026-12-26, 04:52 to 05:13 on the disk-based tables. Machine B |
| Command | `eval-tpcc-run.sh SET e3`; `SKEWNESS=S E3_W_RATE=64/min eval-tpcc-run.sh SET e3-w8` (S = 0, 0.5, 1, 1.5, 2, 2.5; at 0 with `OUT=.../eval-e3-w8-s0-SET-r1`); Dory on SQL Server: `METHODS=dory-SET OUT=.../eval-e3-s1.5-SET-dory-r1 eval-tpcc-run.sh SET e3` (SET 2pl and occ), on 2pl 128 a minute twice more with `OUT` naming the directory |
| Model | The LLM replay of the TPC-C agent's calls |
| Hardware limits | The database containers' CPUs not limited (8), 16 GB each; PostgreSQL's `max_connections` 600 |
| Databases | PostgreSQL (Plain, Long-SSI, Dory); SQL Server disk-based (Long-2PL) and memory-optimized (Long-OCC, Long-OCC + Cache); for the Dory backends figure, (a)(b)'s points with Dory (2PL) on Long-2PL's tables and Dory (OCC) on Long-OCC's; commits that do not wait for the log's flush on the run database (synchronous_commit off, DELAYED_DURABILITY FORCED); on PostgreSQL also enable_seqscan off and jit off, for every method (the ten rows of the district table are otherwise read by a sequential scan, for which SSI takes a read lock on the whole table); the database is restored from a template before every run |
| Parameters | Open loop, up to 512 requests in flight (256 in the points of 2026-12-21), more than any of the points had, so none waits its turn. A request's district and customer follow a Zipf distribution of skewness s over the districts of all warehouses, ten each, in one list, and over the district's customers. (a)(b): one warehouse, s = 1.5, where the hottest district gets half of the requests; 4, 8, 16, 32, 64 and 128 requests a minute. (c)(d): 8 warehouses, 64 a minute; s = 0, 0.5, 1, 1.5, 2 and 2.5: the hottest district gets 1.3%, 6%, 20%, 42%, 61% and 75% of the requests on average. A point's requests arrive for 2 minutes, at least 10. A request is tried until its deadline, 100 s from the arrival, under every method. The points where a request took that long, every point of Long-OCC + Cache and every one where a long transaction was tried again are in the next two tables, with a 300 s deadline; in the others the deadline changes nothing. Seed 42, one run a point, but three for Dory (2PL) at 128 a minute and for seven of Long-2PL's points (the second of those tables). Dory (2PL) ran commit 31edb44. The runs up to 64 a minute, (c)(d)'s too: PostgreSQL's beside SQL Server's; Dory's on their own; the points of 2026-12-21 beside runs of task 8 or of the other database. Every planned request was sent and every model call replayed. |
| Raw results | With this deadline: `eval-e3-s1.5-{pg,2pl,occ}-r1` (15 runs), `eval-e3-w8-s{0,0.5}-{pg,2pl}-r1` (6), `eval-e3-w8-s{1,1.5,2,2.5}-pg-r1` (7), `eval-e3-s1.5-{2pl,occ}-dory-r1` (13); no request timed out. Dory (2PL)'s three runs at 128 a minute have mean latencies of 16.0, 15.7 and 15.9 s. Plain's points of 2026-12-21 ran with jit on, which none of its statements costs enough to use. |
| Deliverables | `scaling-tpcc.pdf`, `table3-tpcc-cost.tex`, `e3-scaling-tpcc.csv`, `table3-tpcc-cost.csv`; `backends-rate-tpcc.pdf`, `e3-backends-tpcc.csv`; `success-rate.pdf` (panels c, d), `success-rate.csv` |

## E3 again: the 300 s deadline

| Item | Record |
| --- | --- |
| Date | 2026-12-29, 15:40 to 23:45; machine B |
| Commit | 1ca8968 for Dory, 148d327 with the change that gives it dory-c2's tools for Long-OCC + Cache |
| Command | `METHODS=M SKEWNESS=1.5 DEADLINE=300 E3_RATES=R/min eval-tpcc-run.sh SET e3`; `METHODS=M SKEWNESS=S DEADLINE=300 E3_W_RATE=64/min eval-tpcc-run.sh SET e3-w8`; `OUT` naming the directory |
| Model, limits, databases | As E3 |
| Parameters | As E3, with a 300 s deadline and up to 512 requests in flight, more than a point has. Dory's points where a request had taken 100 s: on PostgreSQL and on the memory-optimized tables at 128 a minute, and on PostgreSQL at s = 2.5 with 8 warehouses. Long-OCC + Cache at 4 a minute, where nothing was tried again, with dory-c2's tools, as at its other points (next table), so that what its model reads is what Dory's reads. Seed 42, one run a point, one run at a time. Every planned request was sent and every model call replayed |
| Raw results | With this deadline: `eval-e3-s1.5-{pg,occ}-r1` (2 runs), `eval-e3-s1.5-occ-dory-r1` (1), `eval-e3-w8-s2.5-pg-r1` (1); no request timed out |
| Deliverables | As E3 |

## E3 again: the long transactions with task 8's waits

| Item | Record |
| --- | --- |
| Date | 2027-01-01, 03:31 to 06:50, and Long-2PL's second and third runs 08:04 to 09:39, and its run at 32 a minute 15:22 to 15:27; machine B |
| Commit | 148d327 with the changes that give Long-OCC + Cache dory-c2's tools and the long transactions task 8's waits; Long-2PL's run at 32 a minute bbab0d3 with `TPCC_UPDATE_LOCKS` (`agent-tpcc/openai_agents/tpcc_agents.py`) |
| Command | `RETRIES=task8 METHODS=M SKEWNESS=1.5 DEADLINE=300 E3_RATES=R/min eval-tpcc-run.sh SET e3`; `RETRIES=task8 METHODS=M SKEWNESS=S DEADLINE=300 E3_W_RATE=64/min eval-tpcc-run.sh SET e3-w8`; `OUT` naming the directory |
| Model, limits, databases | As E3 |
| Parameters | As E3, with a 300 s deadline. Before a request is tried again a long transaction waits 1 ms and then 1.5 times longer each time, up to 2 s, as in task 8, and only the deadline cuts an attempt (E7's Long-SSI and E10's long transactions wait 1 s, twice as long each time, up to 8 s, and an attempt is cut at 180 s). Every point of Long-SSI, Long-2PL, Long-OCC and Long-OCC + Cache where a request was tried again with either wait: all but those at 4 a minute and Long-2PL's at 8 a minute and at s = 0 and 0.5 with 8 warehouses. Long-2PL at 32 a minute ran with `TPCC_UPDATE_LOCKS=1`: the long transaction takes the update lock on its district's row before its first read, as task 8's reads the seat rows under update locks, so requests for one district wait for each other there; at Long-2PL's other points it takes that lock when it places the order, after it has read the district's orders under shared locks, and two such requests deadlock. Seed 42, one run a point, three for Long-2PL at 64 and 128 a minute and from s = 1 on, one run at a time. Every planned request was sent and every model call replayed; every request that did not succeed timed out |
| Raw results | `eval-e3-s1.5-{pg,2pl,occ}-r1` (23 runs), `eval-e3-w8-s{0,0.5}-{pg,occ}-r1` (6), `eval-e3-w8-s{1,1.5,2,2.5}-{pg,2pl,occ}-r1` (24) |
| Timed out | (a)(b), of 64, 128 and 256 requests at 32, 64 and 128 a minute: Long-SSI 0, 22 and 89; Long-2PL 0, and 34, 62 and 34, 183, 196 and 179 in its three runs at 64 and 128; Long-OCC 0, 21 and 83; Long-OCC + Cache 0, 0 and 21. (c)(d), of 128 at s = 1, 1.5, 2 and 2.5: Long-SSI 0, 12, 29 and 51; Long-2PL 0 in all three, 46, 46 and 50, 98, 101 and 85, 97, 97 and 107; Long-OCC 0, 7, 26 and 48; Long-OCC + Cache none |
| Long-2PL's runs | At 32 a minute, one run: 20.0 orders a minute, 5.1 model calls a completed request, no deadlock. The others, orders a minute: 21.5, 15.0 and 16.5 at 64, 23.0, 17.0 and 23.5 at 128; 46.0, 46.0 and 46.5 at s = 1, 31.0, 25.5 and 29.5 at 1.5, 9.0, 9.0 and 17.5 at 2 and 11.0, 10.5 and 10.5 at 2.5. Model calls a completed request, all of the run's calls counted: 16.9, 40.1 and 18.7; 56.8, 40.1 and 35.8; 5.3, 5.3 and 5.2; 35.4, 16.5 and 21.4; 235.9, 99.1 and 157.3; 198.5, 186.1 and 357.3. The figures have the run with the fewest at each point (the first and third; the third, second, second and second), and the bars in Figure 6 go from the least to the most of the three |
| Deliverables | As E3 |

## E4: Table 4, correctness under concurrent updates

Not one of `data/`'s sets: its results, its figures and its table are in `tau-bench/`. What the first table says of the
model, the machines and the commit does not hold for it.

| Item | Record |
| --- | --- |
| Date | 2026-12-31, 08:19 to 09:50; the code of eb5fc29, but for one condition added afterwards to the note a round keeps of its searches |
| Command | From `tau-bench/`, two at the same time: `python -m premise_bench.task8_correctness_compare run --config main,o0.25,o0 --output DIR` and the same with `--config o0.75,o0.5,disjoint,serial,agents-only,retime-only`, each with databases of its own (`TASK8_CORRECTNESS_DATABASES`); the two directories were put together afterwards |
| Program | `task8_openai_agents.py` (openai-agents 0.24.0, Python 3.12): Plain, Long-SSI and Dory (dory-c2) with early validation, all three with dory-c2's tools |
| Model | Scripted answers, no replay: each call takes 1 s, but for a task's first, which only looks the customer up and has no delay; 5 calls a task without retries |
| Hardware limits | Another machine than A and B: two AMD EPYC 7473X (48 cores, 96 threads), 2 TB of memory, the client and the database on it. PostgreSQL's container 4 GB of memory, its CPUs not limited |
| Databases | PostgreSQL 16.11, `shared_buffers` 128 MB, `max_connections` 200, full durability; every transaction SERIALIZABLE. The three methods of a configuration ran at the same time, each in a database of its own, which is made again from a template before every run |
| Parameters | 16 threads; a run is 10 rounds of 16 tasks, one booking each (160 tasks). In a round the 16 searches and up to three seat holds, fare changes or retimings run one at a time in an order drawn in advance; then the tasks confirm and book. Budget $400: two seats up to a fare of $191, one from $209 on; the booking tool charges the fare at the time of booking. o, the share of a round's tasks on one date, is 0, 0.25, 0.5, 0.75 and 1 (`o0` to `o0.75`, and `main` for 1); seeds 0 to 4, so 5 runs and 800 tasks a method and point; deadline 300 s. Controls, one run each: `disjoint` (own dates, no updates), `serial` (one thread, 40 tasks), `agents-only` (o = 1, no updates), `retime-only` (own dates, retimings only) |
| Raw results | `tau-bench/results/task8-correctness-w16-d1`: 87 runs, all valid, every task booked; `runs.jsonl` has each run's rounds and tasks, `manifests/` the schedules |
| Results | At o = 1, of 800 bookings: Plain 178 wrong (22%) and a conflict cycle in all 50 rounds; Long-SSI and Dory none of either. Mean / P95 latency 4.9 / 5.4 s, 39.4 / 71.2 s and 5.9 / 7.0 s; LLM calls a task 5.00, 38.52 and 5.06. The other points: the README beside the results |
| Deliverables | In `tau-bench/plots/task8/figures/`: `task8-correctness-correct.pdf`, `task8-correctness-llm-calls.pdf`, `task8-correctness.csv`, `task8-correctness-table.tex` |

## E5: Figure 7a

| Item | Record |
| --- | --- |
| Date | 2026-12-19, started 20:08 (pg), 20:31 (2pl), 21:34 (occ); Dory, and every line at d = 0.1 s, 2026-12-28, 21:43 to 22:05, commit 34dee86; machine A |
| Command | `PER_WORKER=3 eval-task8-run.sh SET e5`; `DELAYS` names the delays to run |
| Model | No replay: every call takes a fixed delay d and gets task 8's scripted answer |
| Hardware limits | As E1 |
| Databases | As E1 |
| Parameters | Closed loop, 30 workers with 3 requests each, h = 0.9, d = 0.1, 0.25, 0.5, 1, 2, 4, 5 and 8 s, deadline 5400 s, seed 0, one run a point; every request booked |
| Raw results | `eval-e5-{pg,2pl,occ}` (48 runs). Plain at d = 0.1 s runs with 34dee86, where its booking locks the row first; its other points are of 2026-12-19. Dory's mean latencies against those of 2026-12-26 (1ca8968, one run a point too): 6.4 against 5.8 s at d = 0.25 s, 6.1 against 5.7 at 0.5, 6.5 against 5.9 at 1, 9.6 against 9.1 at 2, and within 1% from 4 s on. No request was validated twice or repaired in either; its private transactions met more conflicts at small d (138, 162, 61 and 59 against 84, 83, 19 and 0), each followed by a wait |
| Deliverables | `sensitivity.pdf` (panel a), `e5-e6-sensitivity.csv` |

## E6: Figure 7c

| Item | Record |
| --- | --- |
| Date | Started 2026-12-19 22:50 (pg), 2026-12-20 00:31 (2pl), 00:50 (occ); Dory 2026-12-28, 21:53 to 21:58, commit 34dee86; machine A |
| Command | `PER_WORKER=3 eval-task8-run.sh SET e6` |
| Model | The latencies of the recorded GPT-4o calls (`history-from-task8.json`: task 8's calls, each review of a reservation drawn from the calls that pick a reservation); answers scripted |
| Hardware limits | As E1 |
| Databases | As E1 |
| Parameters | Closed loop, 16 workers with 3 requests each, h = 0.9, K = 1, 3, 5 and 7 earlier reservations (N = 4, 6, 8 and 10 calls without retries), deadline 5400 s, seed 0, one run a point; every request booked |
| Raw results | `eval-e6-{pg,2pl,occ}` (24 runs) |
| Deliverables | `sensitivity.pdf` (panel c), `e5-e6-sensitivity.csv` |

## E7: Figure 8, task 8

| Item | Record |
| --- | --- |
| Date | 2026-12-30, 15:55 to 16:28; machine B; the code of 1274a30 (dory-core is c00bd2f's) |
| Command | `eval-ablation-run.sh sweep --lines L --positions A --seeds S --arrivals-per-min 5`, a run each (L of `ssi,base,repair,pushdown,early`), up to 17 at once, each in a process and a database of its own. A task is nearly always waiting for the model, so the runs do not slow each other down |
| Model | The latencies of the recorded GPT-4o calls (`history-from-task8.json`, as E6); answers scripted |
| Hardware limits | PostgreSQL's container 8 CPUs and 4 GB |
| Databases | PostgreSQL, `max_connections` 1200, `shared_buffers` 128 MB, with commits that do not wait for the log's flush (synchronous_commit off) |
| Parameters | Task 8 with seven earlier reservations (K = 7): 11 model calls a task without repairs, the profile's and the paper's N = K + 3 = 10. The flight search comes a = 2, 4, 6 or 8 model calls before the end. Open loop: 32 tasks, one every 12 s (5 a minute), whatever else is running; h = 0.9, no OLTP transactions beside them; deadline 300 s from a task's arrival. So no fare changes, and the seats only through the other tasks' bookings. The lines: Long-SSI with the plain tools; Dory-Base (`base`: the plain tools, no early validation); Base + early repair (`repair`: the plain tools, early validation); Base + observation reduction (`pushdown`: the search tells the model whether there are seats for 2 and for 1 in place of their number, and still the fare; no early validation); Dory (both) (`early`). Seeds 0 to 2; the five lines of a point and seed have the same tasks. |
| Raw results | `eval-ablation-pg`: 60 runs, all valid; 1,864 of the 1,920 tasks booked, 56 timed out |
| Results | Mean latency in s at a = 2, 4, 6, 8: Long-SSI 133.7, 133.7, 133.7, 131.2; Dory-Base 25.4, 28.9, 63.1, 102.2; + early repair 25.5, 25.9, 38.1, 70.2; + observation reduction 25.4 to 25.5 at all four; both 25.5 at all four. Timed out of 96: Long-SSI 13 at every a; at a = 8 Dory-Base 1 and + early repair 3; none elsewhere. A task that timed out counts with the time it took. Long-SSI's snapshot is taken by the first call, so where the search stands changes nothing: its four points are runs of their own with the same tasks and the same latencies drawn, with 455, 455, 455 and 444 serialization failures. At a = 2 a task commits at most 8.0 s after its search, before the next one searches (12 s), so nothing conflicts; at a = 4 that takes up to 13.7 s without a repair, and a task repairs 0.3 times. Early repair is faster than Dory-Base in every seed from a = 4 on, by 3.0, 25.0 and 32.0 s on average (10, 40 and 31%): at a = 8 it begins to repair 1.4 s after the seats changed, Dory-Base 8.3 s, and a task makes 30.4 model calls instead of 43.7. With observation reduction no result a model call had seen changed, so nothing was repaired, early or late, and early validation costs 0.1 s. |
| Deliverables | `ablation.pdf`, `ablation.csv` (mean, lowest and highest run, P95, P99, bookings a minute, success rate, model calls) |

## E7: Figure 8, TPC-C

| Item | Record |
| --- | --- |
| Date | 2026-12-28, 19:54 to 21:40, and with a 300 s deadline 2026-12-30, 07:29 to 10:03, one run at a time; Long-SSI: 2026-12-29, 17:11 to 18:29; machine B; the code as task 8's, of 34dee86 (Long-SSI's too) and of 148d327 |
| Command | `SKEWNESS=S REP=R eval-tpcc-run.sh pg ablation` (S = 1, 1.5, 2, 2.5; R = 1, 2, 3 for the seeds 42, 43, 44), with `BARS` for some of the bars; with `DEADLINE=300` and `OUT` naming the directory for early repair alone at every S, Dory-Base from 1.5 on, observation reduction from 2 on and both at 2.5. Long-SSI, as the same settings at E3's point: `METHODS=postgres SKEWNESS=S DEADLINE=300 eval-tpcc-run.sh pg e3-w8` |
| Model, hardware limits, database | As E3 on PostgreSQL |
| Parameters | Open loop, 64 requests a minute for 120 s (128 requests a run), 8 warehouses, deadline 300 s; the runs of 2026-12-28 had 100 s, and those kept are the ones in which every request ended within it. The lines of task 8: Dory-Base is `dory` without early validation and Base + early repair `dory` with it, Base + observation reduction `dory-c2` without and Dory (both) `dory-c2` with it (`--early-validation off`, `repair`). A point and seed's runs have the same requests. Long-SSI has one run a point, seed 42; before a request is tried again it waits 1 s, twice as long each time, up to 8 s, and an attempt is cut at 180 s, where E3's runs of the same points have task 8's waits |
| Raw results | `eval-ablation-tpcc-s{1,1.5,2,2.5}-pg-r{1,2,3}` (48 runs of Dory, 18 of them with the 100 s deadline, and Long-SSI's 4, in `-r1`). Every request that did not succeed timed out |
| Results | Mean latency in s at s = 1, 1.5, 2, 2.5, a timed-out request with 300 s: Long-SSI 32.0, 91.7, 149.4, 187.8; Dory-Base 12.3, 26.8, 74.1, 123.1; + early repair 12.4, 25.9, 72.8, 120.5; + observation reduction 11.6, 12.7, 23.3, 43.6; both 11.6, 12.3, 20.3, 40.1. Timed out: Long-SSI 0, 15, 29 and 51 of 128; of 384, Dory-Base 0, 0, 14 and 66, + early repair 0, 0, 10 and 58, none with observation reduction. Early repair on top of observation reduction is faster in every seed at s = 2 (by 2.8 to 3.2 s) and at 2.5 (0.9 to 5.2 s); alone it is slower in one seed of three at s = 2. With the plain tools a request was repaired only when another of its district or of its customer finished during it; with observation reduction only when one of its customer did |
| Deliverables | `ablation-tpcc.pdf`, `ablation-tpcc.csv` |

## E8: Figure 9, task 8

| Item | Record |
| --- | --- |
| Date | 2026-12-20, 07:10 to 09:21, machine A; 8, 10 and 12 requests a minute: 2026-12-22, 13:55 to 15:11, machine A; Dory (2PL), and Dory's requests alone: 2026-12-25; Plain and Dory (PG) beside the OLTP transactions, at all eight points: 2026-12-27, 16:06 to 16:59, commit 69ca4a4, machine A; each load alone up to its limit: 2026-12-22, 11:44 to 12:27, the OLTP transactions on machine A, the requests on machine B |
| Command | `eval-task8-run.sh SET e8-P` (P = A1, A2, A3, T1, T3, T4, T5, T6), `e8-agents-R` (R = 2, 4, 6), `e8-oltp`; `e8-agents-R` (R = 16, 32, 64, 128), `e8-oltp-limit` (`occ` a second time with `OLTP_STREAMS=300,400`); Dory (2PL) as in [Experiment Reproduction](../EXPERIMENT_REPRODUCTION.md) |
| Model | The LLM replay of task 8's calls |
| Hardware limits | As E1; PostgreSQL's `max_connections` 1200 in the runs of the requests alone up to their limit |
| Databases | As E1, with commits that do not wait for the log's flush on the run database; Long-OCC's OLTP transactions are natively compiled procedures; Dory (2PL) runs on Long-2PL's database with Change Tracking off. On PostgreSQL a booking locks its flight's row first: the booking tool begins with `SELECT ... FOR UPDATE` in Plain and in Dory, and Dory begins the later transactions of such a call with that statement; Long-SSI's tool has no such statement, since its snapshot is seconds old by then |
| Parameters | Both loads open loop at fixed rates, h = 0.8, no price change (seat_hold 50%, ops_retime 50%). A1, A2, A3: 4 requests a minute beside 500, 700 and 900 OLTP transactions a second; T1, T3, T4, T5, T6: 2, 6, 8, 10 and 12 a minute beside 700. Requests arrive for 300 s at 2 a minute, 150 s at 4, 6 and 8, 120 s at 10 and 125 s at 12 (10, 10, 15, 20, 20 and 25 requests), the OLTP transactions for the same time, all measured. Deadline 100 s, seed 0, one run a point. Each load alone: the requests at 2, 4 and 6 a minute; the OLTP transactions at 500, 700 and 900 a second, 150 s each. Up to the limit: the long transactions' requests at 16, 32, 64 and 128 a minute (35, 65, 130 and 160 requests, up to 256 in flight); the OLTP transactions at 1200, 1500, 2000 and 2500 a second, on the memory-optimized tables also at 3000 and 4000, 60 s each. |
| Raw results | `eval-e8-{pg,2pl,occ}`, `eval-e8-2pl-dory` (56 runs); alone: `eval-e8-agents-{pg,2pl,occ}`, `eval-e8-agents-2pl-dory`, `eval-e8-oltp-{pg,2pl,occ}`; up to the limit: `eval-e8-agents-limit-{pg,2pl,occ}` (16 runs), `eval-e8-oltp-limit-{pg,2pl,occ}` (14) |
| Deliverables | `hybrid-panels.pdf`, `e8-hybrid.csv` |

## E10: Figure 9, TPC-C

| Item | Record |
| --- | --- |
| Date | SQL Server, and the requests alone on PostgreSQL: 2026-12-21, 15:32 to 17:13; the OLTP transactions alone up to their limit on SQL Server: 2026-12-22, 12:03 to 12:17; every run on PostgreSQL with OLTP transactions: 2026-12-22, 16:58 to 18:04; every method but Dory at T4, T5 and T6, and Long-2PL's skewness check: 2026-12-27, 09:19 to 10:05, commit 8219bc5; Dory on the disk-based tables: 2026-12-27, 11:53 to 14:03, commit 30bc72e; Dory on PostgreSQL: 2026-12-27, 17:32 to 18:37, commit 69ca4a4, whose transactions there begin with the row locks of the Data call they are for; Dory on the memory-optimized tables: 2026-12-26, 08:13 to 08:47, commit 1ca8968; machine A |
| Command | `eval-tpcc-run.sh SET e10-P` (P = A1, A2, A3, T1, T3, T4, T5, T6), `e10-agents`, `e10-oltp`, `e10-oltp-limit`; Dory on SQL Server: `METHODS=dory-2pl` with `2pl`, every P, and `METHODS=dory-occ` with `occ`, P = A1, A2, A3; the skewness check: `SKEWNESS=0` or `2.5`, `METHODS=long-2pl` with `2pl` and `e10-A2`; each of Dory's points twice more with `OUT` naming the directory |
| Model | The LLM replay of the TPC-C agent's calls |
| Hardware limits | As E3 |
| Databases | As E3. The OLTP transactions run SERIALIZABLE on all three, with up to 3 retries after a conflict |
| Parameters | One warehouse, the requests at skewness 1.5 (as E3), the OLTP load not skewed by it; both loads open loop; the OLTP load is go-tpc's standard TPC-C mix (commit 24ca171 with the patches of `agent-tpcc/openai_agents/go-tpc-open/`; 32 threads, a 1 s transaction timeout). A1, A2, A3: 4 requests a minute beside 100, 200 and 300 OLTP transactions a second; T1, T3, T4, T5, T6: 2, 6, 8, 12 and 16 a minute beside 200. Requests arrive for 150 s at 4 a minute, 300 s at 2 and 120 s at the others (10, 10, 12, 16, 24 and 32 requests), the OLTP transactions for the same time; the figure counts what completed in that time. A request is tried until its deadline, 100 s from the arrival, under every method, so a request that conflicts with the OLTP load can still succeed after that load has stopped. Seed 42, one client process; one run a point, but three with the same seed for Dory beside the OLTP transactions. Each load alone: the requests at 2, 4 and 6 a minute; the OLTP transactions at 100, 200, 300 and 400 a second, 150 s each. Up to the limit, 60 s each: 500, 600, 800, 1000, 1200, 1400, 1600 and 2000 a second on PostgreSQL (it commits most, 1,017 a second, at 1200), 350, 400 and 500 on the disk-based tables, 500, 600, 800 and 1000 on the memory-optimized tables; the requests' limits are Figure 6's TPC-C version (a). Dory on SQL Server: every point on the disk-based tables, A1, A2 and A3 on the memory-optimized tables. These tables have no Change Tracking, so Dory counts its validates and a step's deviations there; both limits are 1,000,000, as in task 8, and a transaction outside V waits at most 200 ms for a lock. |
| Raw results | `eval-e10-s1.5-{pg,2pl,occ}-r1` (48 runs); the skewness check: `eval-e10-s{0,2.5}-2pl-r1` (2); alone: `eval-e10-agents-s1.5-{pg,2pl,occ}-r1` (18), `eval-e10-oltp-{pg,2pl,occ}-r1` (12); up to the limit: `eval-e10-oltp-limit-{pg,2pl,occ}-r1` (15); Dory, each point three times with the same seed: on PostgreSQL in `eval-e10-s1.5-pg-r1` (24), on SQL Server in `eval-e10-s1.5-{2pl,occ}-dory-r1` (33). The three runs' mean latencies in s, at A1, A2, A3, T1, T3, T4, T5 and T6: PostgreSQL 11.7, 11.7, 11.8; 14.0, 18.0, 13.5; 22.3, 32.9, 32.1; 13.3, 13.5, 15.5; 13.8, 15.8, 13.8; 13.7, 19.7, 13.3; 20.1, 14.0, 12.5; 14.6, 13.7, 14.3; the disk-based tables 12.1, 12.7, 12.3; 12.3, 13.3, 12.8; 13.3, 15.2, 20.5; 15.1, 12.4, 13.5; 12.7, 12.3, 12.5; 13.2, 12.8, 12.8; 12.5, 12.5, 13.0; 15.5, 12.5, 12.6; the memory-optimized tables, at A1, A2 and A3, 19.5, 28.7, 24.8; 50.5, 63.7, 73.3; 71.9, 72.3, 71.9, where 1, 3 and 4 and then 4, 4 and 4 of 10 requests timed out at A2 and A3. Elsewhere two requests timed out, on PostgreSQL: one in the second run at A3 and one in the first at T5. A run has 10 to 32 requests, and one whose item's stock level keeps changing asks the model for the order again and again (30 and 35 model calls in those two), so these points differ much from run to run: the code of 2026-12-25 (16b4851), run again at A3 on PostgreSQL on 2026-12-27, gave 17.2, 32.6 and 31.8 s, against 16.8, 17.1 and 15.2 on 2026-12-25 (the later runs are not in `data/`). On the disk-based tables at 300 transactions a second the OLTP transactions' mean latency differs much from run to run too, so near the database's limit: alone, in `eval-e10-oltp-2pl-r1`, 1060 ms. A control of three pairs in turn on 2026-12-25, the load alone and beside Dory (16b4851), gave 385, 312 and 371 ms alone and 673, 481 and 648 ms beside Dory (its results are not in `data/`). The skewness check, Long-2PL at A2: 169.7, 170.7 and 197.9 OLTP transactions done a second at s = 0, 1.5 and 2.5, one run each. Every planned request was sent and every model call replayed. |
| Deliverables | `hybrid-panels-tpcc.pdf`, `e10-hybrid-tpcc.csv`; Dory on each database: `backends-tpcc.pdf`, `e10-backends-tpcc.csv` (each of Dory's points in both is the mean of three runs) |

## E8 and E10 at 32 and 64 requests a minute

Figure 9's T-line further on, for four lines: Plain, Long-2PL, Dory (PG) and Dory (2PL). The results are a table in the report; no figure draws them.

| Item | Record |
| --- | --- |
| Date | 2026-12-27, 18:37 to 19:42, commit 69ca4a4, machine A |
| Command | `eval-task8-run.sh SET e8-P` and `eval-tpcc-run.sh SET e10-P` (P = T7, 32 a minute, and T8, 64 a minute), one method at a time (`METHODS`); Dory (2PL) and the repetitions with `OUT` naming the directory |
| Model, limits, databases | As E8 and E10 |
| Parameters | As the T-line: task 8 beside 700 OLTP transactions a second at h = 0.8, TPC-C beside 200 at skewness 1.5 and one warehouse; seeds as there. The requests arrive for 2 minutes: 65 and 130 in task 8, 64 and 128 in TPC-C. In flight at most 48 requests in task 8 on PostgreSQL, where the most was 16, and 256 on SQL Server, where Long-2PL had 102; 512 in TPC-C, where the most was 89 (Long-2PL). So no request waited its turn. One run at a time; one run a point, but three with the same seed for Dory in TPC-C |
| Raw results | `eval-e8-high-{pg,2pl,2pl-dory}` (8 runs), `eval-e10-high-s1.5-{pg,2pl,2pl-dory}-r1` (16); all valid, every planned request sent, every model call replayed |
| Results, task 8 | Dory booked every request on both databases and every OLTP transaction was done, with mean latencies of 5.2 ms at 32 a minute, and at 64 of 14.0 ms (PostgreSQL) and 13.3 ms (the disk-based tables), against 3.1 and 6.8 ms beside Plain. Long-2PL booked 41 of 65 and 35 of 130 requests, and 171 and 153 of the 700 OLTP transactions a second were done. The CSV's OLTP latencies count the transactions done; with those still waiting for a lock at the end, Long-2PL's means are 116 and 121 s |
| Results, TPC-C | At 32 a minute Dory's 192 requests on each database succeeded, and every OLTP transaction was done. At 64 a minute 69 of a run's 128 requests go to one district. Dory (PG): 362 of 384 requests succeeded, 21 of the 22 that timed out were in that district; 0.5% of the OLTP transactions failed after their 3 retries. Its three runs have mean latencies of 30.9, 32.0 and 20.1 s, with 9, 13 and 0 requests timed out. Dory (2PL): 382 of 384 succeeded, and 194, 183 and 198 OLTP transactions a second were done, 95.1% of those that arrived committed. Long-2PL: 43 of 64 and 58 of 128 requests succeeded, 43 and 36 OLTP transactions a second were done, and 7.2% and 2.9% of those that arrived committed |
| Deliverables | `e8-hybrid-high.csv`, `e10-hybrid-high-tpcc.csv` (`plot_eval_section7.py hybrid-high`) |

## E8 at seven points a line

Figure 9 for task 8 from almost nothing to each load's limit, all seven lines.

| Item | Record |
| --- | --- |
| Date | 2026-12-28, 13:42 to 21:43, commit 69ca4a4 and the OLTP transactions in a process of their own (`tau-bench/src/premise_bench/task8_oltp_process.py`), machine A |
| Command | `eval-task8-run.sh SET e8-seven-R-O` (R requests a minute, O OLTP transactions a second), one method at a time (`METHODS`); Dory (2PL) with `METHODS=dory-c2` and `OUT` naming the directory |
| Model, databases | As E8; PostgreSQL with `max_connections` 2000, since the memory for read/write conflicts, which Long-SSI fills, grows with it |
| Parameters | A-line: 60 requests a minute beside 1, 500, 1,000, 1,500, 2,000, 2,500 and 3,000 OLTP transactions a second; T-line: 1, 20, 40, 60, 80, 100 and 120 requests a minute beside 1,500; h = 0.8, seed 0, deadline 100 s. An OLTP stream sends one transaction a second. The requests arrive for 120 s, but for 600 s at 1 a minute (10 requests), 96 s at 100 and 80 s at 120 (160 requests each). Up to 256 requests in flight; the most was 160, so none waited its turn. One run at a time, one run a point |
| Raw results | `eval-e8-seven-{pg,2pl,2pl-dory,occ}` (91 runs): every planned request sent, every model call replayed, no booking inconsistent. In nine of Long-SSI's runs 10 to 61 requests failed because PostgreSQL had no memory left for read/write conflicts (53200): 25, 23, 27, 30 and 20 on the A-line from 1,000 a second on, and 10, 23, 43, 47 and 61 on the T-line from 40 a minute on (the point both lines share counts twice). They count as not booked |
| Latencies | The OLTP latencies count every transaction that arrived; one still queued when the arrivals end counts until then |
| Processor time | From 2,000 OLTP transactions a second on, the process that sends them uses 0.9 to 1.1 processors and PostgreSQL 0.4 to 0.5, so what is done there (1,630 to 1,795 a second beside Plain and Dory) is the sender's limit |
| Results | Dory booked every request at every point, with five model calls each and no repair; mean latency 12.4 to 14.2 s on PostgreSQL and 11.7 to 12.5 s on the disk-based tables, Plain's 11.5 to 12.2 s. Beside Dory (PG) at least 95% of the OLTP transactions done beside Plain were done. Long-2PL booked at most 13.5 requests a minute; Long-SSI and Long-OCC booked none while 500 or more OLTP transactions a second arrived |
| Deliverables | `hybrid-panels-seven.pdf`, `e8-hybrid-seven.csv` (`plot_eval_section7.py hybrid-seven`) |

## E10 at seven points a line

Figure 9 for TPC-C from almost nothing to 90 requests a minute and 600 OLTP transactions a second. Six lines: Plain, Long-SSI, Long-2PL, Long-OCC, Long-OCC + Cache and Dory (PG).

| Item | Record |
| --- | --- |
| Date | 2026-12-29, 13:21 to 23:00, commit 148d327; Long-OCC + Cache with the change that gives it dory-c2's tools; Dory 2026-12-30, 10:30 to 12:30, with dory-core of 506c15a (on PostgreSQL fewer messages to the database, and transactions that begin with the same row lock wait for their turn in the client), the rest 863de5c; machine A |
| Command | `METHODS=M DEADLINE=300 eval-tpcc-run.sh SET e10-seven-R-O` (R requests a minute, O OLTP transactions a second), one method at a time; Long-OCC + Cache and the repetitions with `OUT` naming the directory |
| Model, limits, databases | As E10 |
| Parameters | A-line: 45 requests a minute beside 1, 100, 200, 300, 400, 500 and 600 OLTP transactions a second; T-line: 1, 15, 30, 45, 60, 75 and 90 requests a minute beside 300. The lines cross at the middle of both ranges. One warehouse, the requests at skewness 1.5, the OLTP load as in E10; deadline 300 s, seed 42. The requests arrive for 2 minutes, for 10 at 1 a minute (10 requests), and the OLTP transactions for the same time; the figure counts what ended in that time. Up to 512 requests in flight, more than a point has. One run at a time, one run a point, but three with the same seed for Dory |
| Raw results | `eval-e10-seven-s1.5-2pl-r1` (13 runs), `eval-e10-seven-s1.5-occ-r1` (26: Long-OCC and Long-OCC + Cache), `eval-e10-seven-s1.5-pg-r1` (65: Plain, Long-SSI and Dory, whose points have three); every planned request sent, every model call replayed |
| OLTP numbers | The throughput counts the transactions that committed, and the latency, from a transaction's arrival, is theirs. Alone, the memory-optimized tables commit 251 a second at 300 (`eval-e10-oltp-occ-r1`), so beside Long-OCC and Long-OCC + Cache most of what is missing there is not the requests' doing |
| Results | Dory: all 3,540 requests succeeded, and 97% to 100% of the OLTP transactions that arrived committed; its requests slow down as the OLTP rate rises, from 12.7 s and no conflict a request at 1 a second to 16.5 s and 4.3 conflicts at 300 and 47.5 s and 31.7 conflicts at 600. Its three runs differ most at 60 requests a minute (28.0 to 52.5 orders a minute). Long-2PL completes about as many orders as Dory at 500 and 600 a second (19.5 and 14.5 against 20.3 and 15.7 a minute, within what Dory's runs differ by) and at 1 and 15 requests a minute, and fewer elsewhere, while the OLTP transactions wait for its locks: at 45 requests a minute at most 9.8 a second commit. Long-SSI, Long-OCC and Long-OCC + Cache complete none from 200 a second on. Timed out over the 13 points, of 1,180 requests a line: Plain 0, Long-SSI 278, Long-2PL 312, Long-OCC 276, Long-OCC + Cache 30 |
| Deliverables | `hybrid-panels-seven-tpcc.pdf`, `e10-hybrid-seven-tpcc.csv` (`plot_eval_section7.py hybrid-seven-tpcc`) |

## Differences from the plan

- The LLM replay instead of live GPT-4o calls, but for one point of Figure 6 run on both. E5 keeps a fixed
  delay; E6 replays latencies only.
- Shorter windows: about 2 minutes a point in E1 and E3, 150 to 300 s in E8 and E10.
- A request's deadline is 300 s in Figures 6 and 8 and in the seven-point figure for TPC-C, and 100 s in Figure 9.
- One run a point (the plan asks for at least three in E3); only points that did not look stable were run again.
- TPC-C's long transactions wait before a retry as task 8's do in E3; in E7 (Long-SSI) and E10 they wait longer (E3's last table).
- The arrival rates of Figure 6 (E1 and E3) go from 4 to 128 a minute. 2 and 256 a minute were run too and are not
  drawn (last section); at 2 every line is where it is at 4.
- (c)(d) are at 64 a minute in E1 and E3.
- TPC-C runs at Zipf skewness 1.5 (the requests' districts and customers), at one warehouse, in E3 (a)(b) and E10;
  E3 (c)(d) vary that skewness at 8 warehouses. At one, a district gets a request every 9.4 s at 64 a minute even at
  s = 0, about as long as a request takes, so the requests overlap there without a hot spot.
- E7 compares Long-SSI and four configurations of Dory, on task 8 and on TPC-C, and a point has 3 seeds. Task 8's version has no
  OLTP transactions beside the agents, and its 32 tasks arrive one every 12 s, where the paper's text has 16 workers with
  two tasks each: workers that begin at once search and book together again and again, whatever a is.
- E8's T line also has 8, 10 and 12 requests a minute, E10's 8, 12 and 16; four of the lines ran at 32 and 64 too, in a table; both also ran at seven points a line, from almost nothing to high loads of both kinds.
- E8's databases have all 8 CPUs, and Long-OCC's OLTP transactions are natively compiled procedures.
- Lines added: Long-OCC + Cache in Figures 6, 7 and 9; Dory (2PL) in Figure 9, where Dory on PostgreSQL is called Dory (PG); for TPC-C it is in the tables and the CSV, and the figure does not draw it. Plain is drawn in the seven-point figures only.
- Figures added: Dory on each database, for task 8 (`backends`, and `backends-db` without the model's time) and beside TPC-C's OLTP load (`backends-tpcc`).
- E4 (Table 4), which the plan leaves as it was, was run again on the OpenAI Agents SDK.
- Not run: Figure 7b (its measured calls are the paper's).
- E1's comparison of Dory and the long transactions on the same database is there at h = 0.9 (the Dory backends figure) and,
  at 64 a minute, at h = 1, which the paper's text also quotes (`eval-e1-dory-h1-{2pl,occ}`, `eval-e1-skew-64-pg`; in
  `e1-backends.csv`, not drawn).

## Runs that are not in this directory

Up to commit 1aca40b the runs with a 300 s deadline, those of Long-OCC + Cache with dory-c2's tools and those made again with the
same seed were in sets of their own (`dl300`, `occ-cache` and `-again<N>` in the names); the runs are the same.

Figure 6's earlier runs of the points that now have a 300 s deadline (66 runs, with one of 100 s; the long transactions' at 64 and 128
a minute in task 8 were `eval-e1-wide-*`), and TPC-C's runs of Long-OCC + Cache with the plain tools among them, are in commit
148d327 under `final-report/data`, in the sets of the same names. TPC-C's runs in which the long transactions waited 1 to 8 s before a
retry (41) are in commit cdcadea, in the sets of the same names; four of them, Long-SSI's from s = 1 on with 8 warehouses, are Figure 8's.

Figure 7's earlier runs of Dory (11, of 2026-12-25 and 26) and the line it had without views and handles, Dory-Full-History
(`eval-e5-pg-full`, `eval-e6-pg-full`, 11 runs), are in commit 34dee86 under `final-report/data`.

Figure 8's earlier runs, with four lines (predicate pushdown and variable binding apart; 67 runs of 2026-12-25), are in
commit 34dee86 under `final-report/data/eval-ablation-pg`. TPC-C's runs with a 100 s deadline that some requests reached (18)
are in commit 148d327, in the sets `eval-ablation-tpcc-s<S>-pg-r<R>`. Task 8's runs of 2026-12-28 beside OLTP transactions (36: Dory-Base,
observation reduction and both, with views and handles) are in commit 3fd33ce, in `eval-ablation-pg`; those of 2026-12-30 with 16 workers
that all begin at once (60, the five lines) in commit c00bd2f, and those with a task every 15 s (60) in commit 1274a30, in the same set.

`data/` holds the sets the figures and tables use. The others are in the repository's history, in commit 5776965
under `final-report/data` and `final-report/machine-comparison`:

| Sets there | What they are |
| --- | --- |
| `eval-e1-high-*`, `eval-e1-dory-high-*` | Task 8 at 256 a minute (and at 128, 512 and 1,024), valid, not drawn |
| `eval-e1-skew-{pg,2pl,occ}` | Figure 6 (c)(d) at 32 a minute, valid, not drawn: they are at 64 |
| `superseded-fourclients-*` | Points whose requests four client processes sent |
| `superseded-beside-tpcc-*` | Dory on SQL Server at 256 a minute while TPC-C runs used the machine |
| `superseded-3retries-*` | TPC-C where the long transactions gave up after three retries |
| `superseded-jit-*` | Dory on TPC-C with PostgreSQL's jit on |
| `superseded-skew0-*` | TPC-C at skewness 0 |
| `superseded-counting-limits-*` | Dory on SQL Server beside TPC-C's OLTP load with Dory's default counting limits (5 validates an attempt, 3 deviations of a step) |
| `superseded-machine-a-*` | First runs of five E10 sets |
| `machine-comparison/` | The A/B runs that compared the two machines |

Dory's runs from before 2026-12-25 are in commit d3299aa, nine of their points as first run in commit e58b301, and E10's runs on PostgreSQL
with its OLTP transactions at READ COMMITTED, without retries, are in commit cea32da, both in the sets of the same names
under `final-report/data`. The first runs (2026-12-25, 16b4851) of the points run again on 2026-12-26 are there in commit 4be0700, and Dory's runs of E10 on PostgreSQL and on the disk-based tables from before 2026-12-27 (24) in commit 9b8c2ee. E8's earlier runs of Plain and of Dory on PostgreSQL beside the OLTP transactions (16), whose bookings did not lock the row first, are in commit 2c9760a, and so are E10's of Dory on PostgreSQL made on 2026-12-27 with 30bc72e (24), before Dory's transactions there began with the row locks.

So are, in commit 5c905d7, 47 valid runs of E1 and E3 that no figure or table uses: task 8 at 2 a minute without Dory
(5) and the long transactions' points with at most 48 requests in flight that `eval-e1-wide-*` has with 256 (20); TPC-C
at 2 and at 256 a minute (12), and at 128 with s = 2 and 2.5 without Dory (10). TPC-C at 64 a minute with s = 0, 0.5,
1, 2 and 2.5 at one warehouse (30 runs, valid), which Figure 6 (c)(d) had before the runs at 8 warehouses, are in commit
50c5642 (`eval-e3-s{0,0.5,1,2,2.5}-*`).
