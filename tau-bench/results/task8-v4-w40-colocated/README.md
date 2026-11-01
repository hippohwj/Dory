# Four methods at 40 workers on fixture version 4, client beside the server

All four methods (plain, long-ssi, dory, dory-facts), 40 workers x 4
requests, private, hotspot:0 and hotspot:0.9, d = 1 s, seed 0, on fixture
version 4 (`task8_common.PHYSICAL_DESIGN`): hash indexes on
reservations.user_id, reservations.reservation_id and
booking_audit.booking_id, each with HASH_BUCKETS (1024) buckets or more;
flight_dates with fillfactor 30, clustered by (flight_number, date);
booking_audit unanalyzed (autovacuum off) and keeping its pages. Tables,
columns, constraints, rows and the task code are as at 33bdcd7. The runner
ran on the PostgreSQL server's machine (PostgreSQL 16.11, max_connections
200), as in `task8-check-w40-longssi`. `config.json` records `33bdcd7-dirty`.

    python -m premise_bench.task8_compare run --workers 40 \
        --policies private,hotspot:0,hotspot:0.9 --reasoning-seconds 1 --seeds 0 \
        --output results/task8-v4-w40-colocated
    python -m premise_bench.task8_locks sample --output results/task8-v4-w40-colocated/locks.jsonl

All 12 runs are valid; every request booked.

| policy | plain | long-ssi | dory | dory-facts |
|---|---|---|---|---|
| private, batch s | 22.2 | 21.9 | 24.7 | 25.0 |
| hotspot:0, batch s | 21.2 | 40.1 | 35.8 | 26.6 |
| hotspot:0.9, batch s | 33.2 | 639.0 | 433.7 | 190.9 |
| hotspot:0, consistent share | 0.769 | 1.0 | 1.0 | 1.0 |
| hotspot:0.9, consistent share | 0.156 | 1.0 | 1.0 | 1.0 |

long-ssi's serialization failures:

| policy | failures | retried to the same results | reasoning calls / request |
|---|---|---|---|
| hotspot:0, fixture version 1 (`task8-v1-w40-longssi-colocated`) | 2624 | 2574 | 59.0 |
| private | 6 | 6 | 4.15 |
| hotspot:0 | 81 | 13 | 5.59 |
| hotspot:0.9 | 2508 | 1 | 51.0 |

What the run shows:

- Unrelated requests no longer conflict: at private, where no two requests
  share a row, long-ssi takes as long as plain. At hotspot:0 it went from
  691 s on fixture version 1 to 40 s, and most of its failures there
  changed the retry's results: the 160 requests spread over the 64 shared
  flight/date groups, about 2.5 a group, so those are real conflicts that
  long-ssi answers by running the whole request again.
- The lock samples hold no lock on reservations_pkey or on booking_audit's
  unique btree; one bucket of the three hash indexes had at most three
  holders at once. The pages of reservation_flights, reservation_payments
  and reservation_passengers held by up to 78 transactions are those of
  the past reservations, which bookings read and do not write.
- Dory's validations met 0.03 (dory) and 0.01 (dory-facts) conflicts per
  request at private.
- hotspot:0.9 is contention on one flight_dates row: long-ssi's failures
  there are all real (one retried to the same results), and dory's and
  dory-facts' bookings outside V meet the row too (833 and 1550
  serialization failures at a statement, and 29 lock timeouts, 55P03, in
  dory-facts).
