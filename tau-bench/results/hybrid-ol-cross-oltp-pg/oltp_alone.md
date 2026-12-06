| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 50 | 0.1 | 300.002 | 30000.082 | 29999.978 | 1.206 | 1.147 | 0.521 | 0 | 0 | 9 | 348.695823 | 6973.9165 | 8326.8717 | yes |
| hotspot:0.8 | open | 70 | 0.1 | 300.002 | 42000.026 | 41999.873 | 1.497 | 1.092 | 0.841 | 0 | 0 | 9 | 488.646267 | 9772.9253 | 11669.2425 | yes |
| hotspot:0.8 | open | 90 | 0.1 | 300.003 | 54000.132 | 53999.887 | 3.84 | 1.1 | 3.175 | 0 | 0 | 9 | 628.010834 | 12560.2167 | 14997.1907 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
