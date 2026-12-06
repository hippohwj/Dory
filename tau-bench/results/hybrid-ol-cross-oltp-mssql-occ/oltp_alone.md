| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 50 | 0.1 | 300.002 | 30000.095 | 29999.977 | 3.818 | 2.052 | 2.547 | 0 | 0 | 9 | 348.695811 | 6973.9162 | 8326.8714 | yes |
| hotspot:0.8 | open | 70 | 0.1 | 300.002 | 42000.055 | 41999.894 | 5.97 | 2.173 | 4.752 | 0 | 0 | 9 | 488.646511 | 9772.9302 | 11669.2484 | yes |
| hotspot:0.8 | open | 90 | 0.1 | 300.003 | 54000.148 | 53999.902 | 87.742 | 658.135 | 86.476 | 0 | 0 | 9 | 628.011015 | 12560.2203 | 14997.1951 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
