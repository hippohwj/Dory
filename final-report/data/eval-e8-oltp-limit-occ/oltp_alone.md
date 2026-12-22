| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 120 | 0.1 | 60.002 | 72000.048 | 71999.104 | 0.522 | 1.012 | 0.139 | 0 | 0 | 4 | 875.539784 |  |  | yes |
| hotspot:0.8 | open | 150 | 0.1 | 60.003 | 90000.641 | 89999.249 | 1.745 | 0.996 | 1.373 | 0 | 0 | 4 | 1094.905534 |  |  | yes |
| hotspot:0.8 | open | 200 | 0.1 | 60.006 | 120000.353 | 119998.079 | 2.724 | 0.776 | 2.402 | 0 | 0 | 4 | 1459.623328 |  |  | yes |
| hotspot:0.8 | open | 250 | 0.1 | 60.01 | 150000.193 | 149997.113 | 4.685 | 0.963 | 4.366 | 0 | 0 | 4 | 1825.633432 |  |  | yes |
| hotspot:0.8 | open | 300 | 0.1 | 60.013 | 180000.699 | 179995.495 | 25.642 | 221.976 | 25.31 | 0 | 0 | 4 | 2190.746347 |  |  | yes |
| hotspot:0.8 | open | 400 | 0.1 | 60.234 | 237551.868 | 206228.424 | 3915.09 | 8739.597 | 3730.67 | 0 | 0 | 4 | 2447.328499 |  |  | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
