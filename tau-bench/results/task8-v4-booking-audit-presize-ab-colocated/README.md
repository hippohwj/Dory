# Does booking_audit's hash index need its rows inserted and rolled back?

Fixture version 4 builds booking_audit's hash index on the empty table, where
PostgreSQL gives it two buckets, then inserts rows in a savepoint and rolls
them back so the index splits into 1024 buckets, and VACUUMs the table
keeping its pages. `two-buckets/` ran on a template built the same way
without that insert and without the VACUUM of booking_audit (with neither,
the empty, never-vacuumed table still plans the lookup through the hash
index; vacuumed with no pages it would plan a sequential scan): the hash
index kept two buckets, everything else as in version 4. `v4/` is version 4
again, run right after it. long-ssi, 40 workers x 4 requests, d = 1 s,
seed 0, client beside the server.

| | two buckets | version 4 |
|---|---|---|
| private, batch s | 38 | 22 |
| private, failures (retried to the same results) | 90 (90) | 5 (5) |
| private, reasoning calls / request | 6.2 | 4.1 |
| hotspot:0, batch s | 45 | 36 |
| hotspot:0, failures (retried to the same results) | 147 (75) | 76 (5) |
| booking_audit hash: peak holders of one page | 34 | 2 |

With two buckets every booking's insert lands on a page most of the other
transactions have read, as with the unique btree before version 3.
