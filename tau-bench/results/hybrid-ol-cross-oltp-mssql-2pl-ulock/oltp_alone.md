| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 50 | 0.1 | 300.002 | 30000.145 | 29999.997 | 1.517 | 1.886 | 0.423 | 0 | 0 | 9 | 348.696048 | 6973.921 | 8326.8771 | yes |
| hotspot:0.8 | open | 70 | 0.1 | 300.002 | 42000.06 | 41999.905 | 2.205 | 1.98 | 1.143 | 0 | 0 | 9 | 488.646633 | 9772.9327 | 11669.2513 | yes |
| hotspot:0.8 | open | 90 | 0.1 | 300.002 | 54000.016 | 53999.799 | 6.332 | 2.921 | 5.268 | 0 | 0 | 9 | 628.009363 | 12560.1873 | 14997.1553 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
