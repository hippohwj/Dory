# long-ssi at 40 workers on fixture version 1, client beside the server

The before case for `task8-v4-w40-colocated`: long-ssi, 40 workers x 4
requests, hotspot:0, d = 1 s, seed 0, at commit 33bdcd7 (fixture version 1:
db.json's schema plus the two search indexes), with the runner on the
PostgreSQL server's machine (PostgreSQL 16.11, max_connections 200), as in
`task8-check-w40-longssi`. `locks.jsonl` holds the SIRead lock samples
(`task8_locks`, with the per-object fields).

    git checkout 33bdcd7
    python -m premise_bench.task8_compare run --methods long-ssi --workers 40 \
        --policies hotspot:0 --reasoning-seconds 1 --seeds 0 --output ...

| | task8-check-w40-longssi | this run |
|---|---|---|
| batch | 690 s | 691 s |
| attempts (160 requests) | 2826 | 2784 |
| most attempts of one request | 132 | 132 |
| reasoning calls per request | 60 | 59 |
| serialization failures | 2666 | 2624 |
| retried to the same results | 2615 | 2574 |
| raised at UPDATE flight_dates / DBOS's step record / INSERT INTO reservations | 1332 / 960 / 362 | 1391 / 924 / 300 |

The run repeats the earlier one: unrelated requests conflict through SSI's
coarse predicate locks, and long-ssi reruns the whole request each time.
