| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 10 | 0.1 | 300.002 | 6000.184 | 6000.166 | 1.454 | 1.952 | 0.284 | 0 | 0 | 4 | 72.794419 | 873.533 | 1016.9142 | yes |
| hotspot:0.8 | open | 20 | 0.1 | 300.002 | 12000.165 | 12000.107 | 1.303 | 1.833 | 0.232 | 0 | 0 | 4 | 145.588372 | 1747.0605 | 2033.8242 | yes |
| hotspot:0.8 | open | 40 | 0.1 | 300.001 | 24000.141 | 24000.082 | 1.495 | 1.805 | 0.445 | 0 | 0 | 4 | 291.692065 | 3500.3048 | 4075.38 | yes |
| hotspot:0.8 | open | 50 | 0.1 | 300.002 | 30000.111 | 30000.048 | 2.154 | 1.648 | 1.166 | 0 | 0 | 4 | 364.835655 | 4378.0279 | 5097.5342 | yes |
| hotspot:0.8 | open | 60 | 0.1 | 300.001 | 36000.116 | 36000.022 | 1.886 | 1.588 | 0.95 | 0 | 0 | 4 | 437.947333 | 5255.368 | 6119.2097 | yes |
| hotspot:0.8 | open | 70 | 0.1 | 300.002 | 42000.078 | 41999.98 | 2.159 | 1.793 | 1.181 | 0 | 0 | 4 | 510.925485 | 6131.1058 | 7138.8825 | yes |
| hotspot:0.8 | open | 80 | 0.1 | 300.001 | 48000.125 | 47999.988 | 2.572 | 1.746 | 1.621 | 0 | 0 | 4 | 583.85625 | 7006.275 | 8157.8439 | yes |
| hotspot:0.8 | open | 90 | 0.1 | 300.002 | 54000.058 | 53999.909 | 2.557 | 1.348 | 1.673 | 0 | 0 | 4 | 656.535301 | 7878.4236 | 9173.0306 | yes |
| hotspot:0.8 | open | 100 | 0.1 | 300.003 | 60000.139 | 59999.877 | 4.008 | 1.341 | 3.137 | 0 | 0 | 4 | 729.500645 | 8754.0077 | 10192.5112 | yes |
| hotspot:0.8 | open | 120 | 0.1 | 300.003 | 72000.156 | 71999.771 | 24.455 | 108.239 | 23.51 | 0 | 0 | 4 | 875.59268 | 10507.1122 | 12233.8931 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
