| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 10 | 0.1 | 300.002 | 6000.189 | 6000.167 | 1.558 | 1.388 | 0.883 | 0 | 0 | 4 | 72.794434 | 873.5332 | 1016.9144 | yes |
| hotspot:0.8 | open | 20 | 0.1 | 300.001 | 12000.179 | 12000.15 | 2.403 | 1.36 | 1.769 | 0 | 0 | 4 | 145.58889 | 1747.0667 | 2033.8315 | yes |
| hotspot:0.8 | open | 40 | 0.1 | 300.001 | 24000.156 | 24000.105 | 4.228 | 1.3 | 3.642 | 0 | 0 | 4 | 291.692341 | 3500.3081 | 4075.3838 | yes |
| hotspot:0.8 | open | 50 | 0.1 | 300.001 | 30000.145 | 30000.061 | 14.631 | 1.179 | 14.077 | 0 | 0 | 4 | 364.835812 | 4378.0297 | 5097.5364 | yes |
| hotspot:0.8 | open | 60 | 0.1 | 300.001 | 36000.137 | 36000.054 | 2.801 | 1.149 | 2.295 | 0 | 0 | 4 | 437.947724 | 5255.3727 | 6119.2152 | yes |
| hotspot:0.8 | open | 70 | 0.1 | 300.001 | 42000.125 | 42000.007 | 3.179 | 1.135 | 2.701 | 0 | 0 | 4 | 510.925823 | 6131.1099 | 7138.8873 | yes |
| hotspot:0.8 | open | 80 | 0.1 | 300.001 | 48000.115 | 47999.978 | 2.746 | 1.099 | 2.293 | 0 | 0 | 4 | 583.856137 | 7006.2736 | 8157.8423 | yes |
| hotspot:0.8 | open | 90 | 0.1 | 300.001 | 54000.1 | 53999.936 | 3.832 | 1.084 | 3.379 | 0 | 0 | 4 | 656.535624 | 7878.4275 | 9173.0352 | yes |
| hotspot:0.8 | open | 100 | 0.1 | 300.002 | 60000.133 | 59999.875 | 4.55 | 1.085 | 4.119 | 0 | 0 | 4 | 729.50022 | 8754.0026 | 10192.5049 | yes |
| hotspot:0.8 | open | 120 | 0.1 | 300.004 | 72000.122 | 71999.882 | 5.417 | 1.105 | 5.004 | 0 | 0 | 4 | 875.594838 | 10507.1381 | 12233.924 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
