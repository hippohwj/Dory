| policy | loop | threads | think | seconds | offered tpm | done tpm | latency avg ms | p95 ms | row wait avg ms | failed | skipped | rows | row writes /s | E avg | E max | valid |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hotspot:0.8 | open | 16 | 5.0 | 241.015 | 112499.173 | 58273.9 | 26364.963 | 79297.47 | 12605.928 | 0 | 0 | 25 | 495.974955 | 9919.4991 | 12215.0282 | yes |

OLTP alone: the OLTP transactions of a configuration with no request beside them. threads: the closed loop's threads, or the open loop's streams. done tpm: transactions that ran, per minute (offered tpm: the open loop's arrivals). latency: a transaction from its start (open loop: its planned arrival) to its end; row wait: the time before it had its row. rows: the rows the requests name. row writes /s: the committed writes a second on a request's row, averaged over the requests. E: those writes times the time a request takes without conflicts (4 d): how many times a request's row changes while the request runs; avg over the requests, max the hottest row's.

w16-h0.8-d5-oltp-r150-3600x10 (w16-h0.8-d5-oltp-r150-3600x10-s0-20261205T095030Z), a level 10 s, commits without the log's flush (FORCED):

| from s | rate /s | arrived /s | done /s | failed | hot row arrived /s | hot row done /s |
|---|---|---|---|---|---|---|
| 0.0 | 150.0 | 150.0 | 150.0 | 0 | 121.3 | 121.3 |
| 10.0 | 300.0 | 300.0 | 300.0 | 0 | 244.4 | 244.4 |
| 20.0 | 450.0 | 450.0 | 450.0 | 0 | 362.2 | 362.2 |
| 30.0 | 600.0 | 600.0 | 600.0 | 0 | 481.7 | 481.7 |
| 40.0 | 750.0 | 750.0 | 750.0 | 0 | 609.5 | 609.5 |
| 50.0 | 900.0 | 900.0 | 900.0 | 0 | 731.0 | 731.0 |
| 60.0 | 1050.0 | 1050.0 | 1050.0 | 0 | 848.3 | 848.3 |
| 70.0 | 1200.0 | 1200.0 | 1157.2 | 0 | 972.7 | 929.9 |
| 80.0 | 1350.0 | 1350.0 | 1155.4 | 0 | 1097.3 | 902.8 |
| 90.0 | 1500.0 | 1500.0 | 1198.2 | 0 | 1203.2 | 901.3 |
| 100.0 | 1650.0 | 1650.0 | 1119.1 | 0 | 1327.5 | 796.7 |
| 110.0 | 1800.0 | 1800.0 | 1191.3 | 0 | 1457.6 | 848.8 |
| 120.0 | 1950.0 | 1950.0 | 1215.4 | 0 | 1573.5 | 838.9 |
| 130.0 | 2100.0 | 2100.0 | 1209.1 | 0 | 1700.2 | 809.3 |
| 140.0 | 2250.0 | 2250.0 | 1108.4 | 0 | 1811.8 | 670.2 |
| 150.0 | 2400.0 | 2400.0 | 1162.0 | 0 | 1940.4 | 702.4 |
| 160.0 | 2550.0 | 2550.0 | 1138.7 | 0 | 2042.0 | 630.8 |
| 170.0 | 2700.0 | 2700.0 | 1140.1 | 0 | 2185.2 | 625.4 |
| 180.0 | 2850.0 | 2850.0 | 1123.2 | 0 | 2298.2 | 571.4 |
| 190.0 | 3000.0 | 3000.0 | 1046.1 | 0 | 2421.6 | 467.5 |
| 200.0 | 3150.0 | 3150.0 | 1100.8 | 0 | 2538.6 | 489.8 |
| 210.0 | 3300.0 | 3300.0 | 1094.9 | 0 | 2668.8 | 463.3 |
| 220.0 | 3450.0 | 3450.0 | 1072.8 | 0 | 2775.1 | 398.5 |
| 230.0 | 3600.0 | 3600.0 | 974.3 | 0 | 2899.7 | 274.5 |

A ramp: the arrival rate rises a level at a time within one run. arrived: the transactions whose planned arrival is in the level; done: those that ended in it (committed or skipped), so one that waited counts where it ran; hot row: the same on the row with the most arrivals.
