| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 16 | 5.0 | 240.588 | 112499.191 | 81608.981 | 10803.442 | 40161.411 | 6559.426 | 0 | 0 | 25 | 809.028031 | 16180.5606 | 19980.5289 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.

w16-h0.8-d5-oltp-r150-3600x10 (w16-h0.8-d5-oltp-r150-3600x10-s0-20261205T094552Z), a level 10 s, commits without the log's flush (off):

| from s | rate /s | arrived /s | done /s | failed | hot row arrived /s | hot row done /s |
|---|---|---|---|---|---|---|
| 0.0 | 150.0 | 150.0 | 150.0 | 0 | 121.3 | 121.3 |
| 10.0 | 300.0 | 300.0 | 300.0 | 0 | 244.4 | 244.4 |
| 20.0 | 450.0 | 450.0 | 450.0 | 0 | 362.2 | 362.2 |
| 30.0 | 600.0 | 600.0 | 600.0 | 0 | 481.7 | 481.7 |
| 40.0 | 750.0 | 750.0 | 750.0 | 0 | 609.5 | 609.5 |
| 50.0 | 900.0 | 900.0 | 900.0 | 0 | 731.0 | 731.0 |
| 60.0 | 1050.0 | 1050.0 | 1050.0 | 0 | 848.3 | 848.3 |
| 70.0 | 1200.0 | 1200.0 | 1200.0 | 0 | 972.7 | 972.7 |
| 80.0 | 1350.0 | 1350.0 | 1350.0 | 0 | 1097.3 | 1097.3 |
| 90.0 | 1500.0 | 1500.0 | 1485.9 | 0 | 1203.2 | 1189.1 |
| 100.0 | 1650.0 | 1650.0 | 1664.1 | 0 | 1327.5 | 1341.6 |
| 110.0 | 1800.0 | 1800.0 | 1799.9 | 0 | 1457.6 | 1457.5 |
| 120.0 | 1950.0 | 1950.0 | 1882.7 | 0 | 1573.5 | 1506.2 |
| 130.0 | 2100.0 | 2100.0 | 1898.0 | 0 | 1700.2 | 1498.2 |
| 140.0 | 2250.0 | 2250.0 | 1856.2 | 0 | 1811.8 | 1418.0 |
| 150.0 | 2400.0 | 2400.0 | 1734.5 | 0 | 1940.4 | 1274.9 |
| 160.0 | 2550.0 | 2550.0 | 1807.5 | 0 | 2042.0 | 1299.6 |
| 170.0 | 2700.0 | 2700.0 | 1818.8 | 0 | 2185.2 | 1304.1 |
| 180.0 | 2850.0 | 2850.0 | 1629.3 | 0 | 2298.2 | 1077.4 |
| 190.0 | 3000.0 | 3000.0 | 1758.7 | 0 | 2421.6 | 1180.3 |
| 200.0 | 3150.0 | 3150.0 | 1730.1 | 0 | 2538.6 | 1119.2 |
| 210.0 | 3300.0 | 3300.0 | 1716.9 | 0 | 2668.8 | 1085.1 |
| 220.0 | 3450.0 | 3450.0 | 1533.3 | 0 | 2775.1 | 858.4 |
| 230.0 | 3600.0 | 3600.0 | 1657.2 | 0 | 2899.7 | 957.2 |

A ramp: the arrival rate rises a level at a time within one run. arrived: the transactions whose planned arrival is in the level; done: those that ended in it (committed or skipped), so one that waited counts where it ran; hot row: the same on the row with the most arrivals.
