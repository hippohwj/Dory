| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 120 | 0.1 | 60.003 | 72000.872 | 71998.835 | 1.119 | 1.764 | 0.318 | 0 | 0 | 4 | 875.536512 |  |  | yes |
| hotspot:0.8 | open | 150 | 0.1 | 60.035 | 90000.592 | 83427.117 | 2227.404 | 4831.238 | 2201.757 | 0 | 0 | 4 | 1001.89629 |  |  | yes |
| hotspot:0.8 | open | 200 | 0.1 | 60.164 | 120000.208 | 85337.546 | 8502.812 | 19068.03 | 7853.204 | 0 | 0 | 4 | 969.231019 |  |  | yes |
| hotspot:0.8 | open | 250 | 0.1 | 60.287 | 150000.224 | 87220.719 | 12498.695 | 27648.98 | 10965.984 | 0 | 0 | 4 | 937.692228 |  |  | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
