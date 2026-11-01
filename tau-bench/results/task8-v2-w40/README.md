# Four methods at 40 workers on fixture version 2

All four methods (plain, long-ssi, dory, dory-facts), 40 workers x 4
requests, private, hotspot:0 and hotspot:0.9, d = 1 s, seed 0, on fixture
version 2: `task8_common.PHYSICAL_DESIGN` (a hash index on
reservations.user_id; flight_dates with fillfactor 30, clustered by
(flight_number, date)). Uncommitted changes on 33bdcd7 (`config.json`
records `33bdcd7-dirty`). PostgreSQL 16.11, max_connections 200; the client
ran on another machine, about 5 ms per round trip.

    python -m premise_bench.task8_compare run --workers 40 \
        --policies private,hotspot:0,hotspot:0.9 --reasoning-seconds 1 --seeds 0 \
        --output results/task8-v2-w40
    python -m premise_bench.task8_locks sample --output results/task8-v2-w40/locks.jsonl

All 12 runs are valid; every request booked.

| policy | plain | long-ssi | dory | dory-facts |
|---|---|---|---|---|
| private, batch s | 45.6 | 145.0 | 40.1 | 47.7 |
| hotspot:0, batch s | 43.2 | 86.6 | 35.7 | 34.5 |
| hotspot:0.9, batch s | 47.2 | 724.9 | 497.6 | 299.2 |
| hotspot:0.9, consistent share | 0.144 | 1.0 | 1.0 | 1.0 |

`summary.md` and `sweep.csv` have every metric.

What the run shows:

- The physical design took long-ssi at hotspot:0 from 754 s (fixture
  version 1 on the same server, `task8-v1-repro-w40-longssi`) to 87 s. The
  lock samples hold no lock on a whole reservations table and no page lock
  on flight_dates in any run.
- What is left of the conflicts between unrelated requests is
  booking_audit's booking_id index: one leaf page that every booking reads
  (the idempotency check) and then inserts into, held by up to 46
  transactions at once, and the whole index while it is still empty at the
  start. At private, where requests share no rows, long-ssi still met 543
  serialization failures, all at COMMIT or at DBOS's step record after the
  booking, and plain 577, all in its booking transaction (448 at COMMIT).
- Dory's validations met their conflicts mostly at its own
  dory_meta.workflow_status (the owner check `SELECT ... FOR UPDATE` and the
  outcome update, both in V): 1.99 (dory) and 3.65 (dory-facts) conflicts per
  request at private, every one followed by a validate that found no
  deviation. Not examined yet.
- hotspot:0.9 is real contention on one flight_dates row: long-ssi's 2701
  failures are all concurrent updates of it; dory and dory-facts wait for it
  in prepare and repair too (their outside-V booking takes the row lock
  before it rolls back; 55P03 when that wait passes 2 s).
- The 5 ms round trip makes every transaction 10 to 20 times longer than in
  the earlier runs (a booking took a median 73 ms in plain here, 4 ms in
  `task8-pilot-1`), so transactions overlap more and conflict more; these
  numbers are not comparable with `task8-concurrency` or the pilot.

Later: fixture versions 3 and 4, with the client beside the server, in
`task8-v3-w40-colocated` and `task8-v4-w40-colocated`.
