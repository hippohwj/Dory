# First check of fixture version 4: long-ssi at private and hotspot:0

long-ssi, 40 workers x 4 requests, d = 1 s, seed 0, client beside the
server, fixture version 4 (hash indexes on reservations.user_id,
reservations.reservation_id and booking_audit.booking_id, each with 1024
buckets or more), right after building it. `task8-v4-w40-colocated` has
all four methods.

| policy | batch s | serialization failures | retried to the same results | reasoning calls / request | most attempts |
|---|---|---|---|---|---|
| private | 21.5 | 5 | 5 | 4.12 | 2 |
| hotspot:0 | 35.3 | 84 | 10 | 5.62 | 5 |

At private, the same run on version 3 (`task8-v3-w40-longssi-private-colocated`)
took 37.9 s with 65 failures. At hotspot:0, 74 of the 84 failures changed
the retry's results, so those are real conflicts: at hotspot:0 the 160 requests spread evenly over the 64
shared flight/date groups, about 2.5 a group.
