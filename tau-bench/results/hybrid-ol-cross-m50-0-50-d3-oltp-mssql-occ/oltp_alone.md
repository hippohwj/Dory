| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 100 | 0.1 | 300.002 | 60000.008 | 59999.847 | 17.467 | 54.872 | 16.5 | 0 | 0 | 4 | 729.499874 | 8753.9985 | 10192.5 | yes |
| hotspot:0.8 | open | 120 | 0.1 | 300.005 | 72000.051 | 71978.556 | 127.009 | 706.632 | 126.047 | 0 | 0 | 4 | 875.301373 | 10503.6165 | 12229.7886 | yes |
| hotspot:0.8 | open | 140 | 0.1 | 300.247 | 84000.04 | 74647.391 | 16303.726 | 37107.17 | 15905.692 | 0 | 0 | 4 | 889.480269 | 10673.7632 | 12409.1116 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
