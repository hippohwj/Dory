| policy | loop | threads | think | seconds | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0 | closed | 4 | 0.25 | 380.001 | 945.471 | 1.139 | 1.638 | 0.007 | 0 | 0 | 61 | 0.345558 | 6.9112 | 14.1579 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the OLTP threads. done tpm: transactions that ran, per minute. latency: a transaction from its start to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
