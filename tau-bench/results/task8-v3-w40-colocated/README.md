# Four methods at 40 workers on fixture version 3, client beside the server

All four methods, 40 workers x 4 requests, private, hotspot:0 and
hotspot:0.9, d = 1 s, seed 0, on fixture version 3: version 2's physical
design plus a hash index on booking_audit.booking_id with 64 buckets (built
on the empty table it had 2; rows inserted and rolled back split it), with
autovacuum off for booking_audit and its pages kept through VACUUM. The
runner ran on the PostgreSQL server's machine (PostgreSQL 16.11,
max_connections 200), as in `task8-check-w40-longssi`; `task8-v2-w40` had
the client on another machine. Superseded by `task8-v4-w40-colocated`.

All 12 runs are valid; every request booked.

| policy | plain | long-ssi | dory | dory-facts |
|---|---|---|---|---|
| private, batch s | 20.6 | 41.6 | 23.7 | 23.9 |
| hotspot:0, batch s | 21.4 | 46.4 | 35.0 | 27.3 |
| hotspot:0.9, batch s | 25.2 | 688.2 | 442.4 | 208.3 |
| hotspot:0.9, consistent share | 0.131 | 1.0 | 1.0 | 1.0 |

- The hash index took booking_audit's lookups: no lock on the unique btree
  in any sample.
- long-ssi still met 76 serialization failures at private, every one
  retried to the same results. `task8-v3-w40-longssi-private-colocated`
  (the same run again with per-object lock samples) found why: the 64
  buckets of both hash indexes were each read by up to 6 transactions at
  once, and the foreign keys of reservation_flights, reservation_passengers
  and reservation_payments look the new reservation ID up through
  reservations_pkey, on the one leaf page all 160 booking IDs go to, which
  every booking inserts into. Fixture version 4 addresses both.
- Dory's validations met 0.06 (dory) and 0.11 (dory-facts) conflicts per
  request at private, against 1.99 and 3.65 in `task8-v2-w40`: with the
  client beside the server, V is short.
- hotspot:0.9 is real contention on one flight_dates row (long-ssi: 2563
  failures, one retried to the same results).

`locks.jsonl` was sampled with `task8_locks` before it recorded per-object
fields.
