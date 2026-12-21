| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 50 | 0.1 | 150.002 | 30000.305 | 30000.06 | 1.17 | 1.446 | 0.216 | 0 | 0 | 4 | 364.734869 |  |  | yes |
| hotspot:0.8 | open | 70 | 0.1 | 150.002 | 42000.154 | 41999.927 | 1.826 | 1.388 | 0.877 | 0 | 0 | 4 | 511.047916 |  |  | yes |
| hotspot:0.8 | open | 90 | 0.1 | 150.002 | 54000.109 | 53999.807 | 2.559 | 1.337 | 1.667 | 0 | 0 | 4 | 656.566462 |  |  | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
