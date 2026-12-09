| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 10 | 0.1 | 300.003 | 6000.144 | 6000.134 | 0.988 | 1.496 | 0.279 | 0 | 0 | 4 | 72.794032 | 873.5284 | 1016.9088 | yes |
| hotspot:0.8 | open | 20 | 0.1 | 300.001 | 12000.168 | 12000.146 | 1.1 | 1.438 | 0.436 | 0 | 0 | 4 | 145.588842 | 1747.0661 | 2033.8308 | yes |
| hotspot:0.8 | open | 40 | 0.1 | 300.001 | 24000.139 | 24000.085 | 1.26 | 1.422 | 0.583 | 0 | 0 | 4 | 291.692108 | 3500.3053 | 4075.3806 | yes |
| hotspot:0.8 | open | 50 | 0.1 | 300.002 | 30000.115 | 30000.009 | 1.421 | 1.373 | 0.762 | 0 | 0 | 4 | 364.835175 | 4378.0221 | 5097.5275 | yes |
| hotspot:0.8 | open | 60 | 0.1 | 300.001 | 36000.107 | 36000.032 | 1.451 | 1.367 | 0.832 | 0 | 0 | 4 | 437.947455 | 5255.3695 | 6119.2114 | yes |
| hotspot:0.8 | open | 70 | 0.1 | 300.001 | 42000.096 | 42000.004 | 1.625 | 1.127 | 1.04 | 0 | 0 | 4 | 510.925788 | 6131.1095 | 7138.8868 | yes |
| hotspot:0.8 | open | 80 | 0.1 | 300.001 | 48000.073 | 47999.964 | 1.593 | 1.232 | 1.005 | 0 | 0 | 4 | 583.855963 | 7006.2716 | 8157.8399 | yes |
| hotspot:0.8 | open | 90 | 0.1 | 300.002 | 54000.028 | 53999.893 | 1.752 | 0.805 | 1.207 | 0 | 0 | 4 | 656.535106 | 7878.4213 | 9173.0279 | yes |
| hotspot:0.8 | open | 100 | 0.1 | 300.002 | 60000.02 | 59999.856 | 3.388 | 0.78 | 2.842 | 0 | 0 | 4 | 729.499984 | 8753.9998 | 10192.5016 | yes |
| hotspot:0.8 | open | 120 | 0.1 | 300.553 | 71795.583 | 71793.949 | 2.808 | 0.769 | 2.258 | 0 | 0 | 4 | 873.058245 | 10476.6989 | 12198.4493 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.
