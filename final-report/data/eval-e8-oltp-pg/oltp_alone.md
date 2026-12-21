| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 50 | 0.1 | 150.001 | 30000.266 | 30000.116 | 0.712 | 0.977 | 0.149 | 0 | 0 | 4 | 364.735552 |  |  | yes |
| hotspot:0.8 | open | 70 | 0.1 | 150.002 | 42000.191 | 41999.97 | 1.242 | 0.912 | 0.689 | 0 | 0 | 4 | 511.048431 |  |  | yes |
| hotspot:0.8 | open | 90 | 0.1 | 150.002 | 54000.087 | 53999.811 | 1.527 | 1.069 | 1.002 | 0 | 0 | 4 | 656.566508 |  |  | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
