| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 120 | 0.1 | 60.003 | 72000.601 | 71999.543 | 0.612 | 1.038 | 0.121 | 0 | 0 | 4 | 875.547131 |  |  | yes |
| hotspot:0.8 | open | 150 | 0.1 | 60.003 | 90000.32 | 89999.0 | 2.653 | 1.169 | 2.151 | 0 | 0 | 4 | 1094.902507 |  |  | yes |
| hotspot:0.8 | open | 200 | 0.1 | 60.006 | 120000.542 | 119995.356 | 8.003 | 8.415 | 7.501 | 0 | 0 | 4 | 1459.586198 |  |  | yes |
| hotspot:0.8 | open | 250 | 0.1 | 60.088 | 150000.942 | 133305.898 | 3067.27 | 7424.999 | 2967.047 | 0 | 0 | 4 | 1589.57771 |  |  | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
