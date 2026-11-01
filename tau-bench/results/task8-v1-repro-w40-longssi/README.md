# long-ssi at 40 workers, fixture version 1, reproduced on a second server

The run of `task8-check-w40-longssi` again (long-ssi, 40 workers,
hotspot:0, d = 1 s, seed 0, the same manifest, sha256 56f02f59…) at commit
33bdcd7 (fixture version 1: db.json's schema plus the two search indexes),
on another PostgreSQL 16 server (16.11, max_connections 200), with the
predicate locks sampled while it ran.

    python -m premise_bench.task8_compare run --methods long-ssi --workers 40 \
        --policies hotspot:0 --reasoning-seconds 1 --seeds 0 --output ...

`locks.jsonl` holds one sample per second of the SIReadLock entries in
`pg_locks` per relation and granularity, in `task8_locks`'s format (plus a
`t` field, seconds since the sampler started); sampling began about 35 s
after the batch started. Summarize it with
`python -m premise_bench.task8_locks summarize locks.jsonl`.

Result: 754 s for the batch (690 s in the first run), 2903 serialization
failures, 2851 of them retried to the same results; 2557 fell on each
worker's first request, which committed one worker at a time. The samples
show what made unrelated requests conflict:

| relation | lock | held by up to |
|---|---|---|
| reservations | the whole table (get_user_details' `WHERE user_id = ?` is a sequential scan) | 41 transactions |
| flight_dates | pages (a search's third row lock on a page becomes a page lock; a page holds about 29 dates) | 35 |
| flight_dates_date_flight | pages (680 of 1735 seat updates were not HOT and added index entries) | 41 |
| booking_audit_booking_id_key | its one leaf page (every booking reads it, then inserts) | 41 |

Fixture version 2 (`PHYSICAL_DESIGN` in `task8_common`) addresses the first
three; see `task8-v2-w40`.
