| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 9 | 1 | 1 | 0 | 90.0% | 0.0062 | FAIL | 303.08 | 3 | 0 | 35.42 | 92.34 | 4.9 | 26.8 | 229 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 2 | 8 | 8 | 0 | 20.0% | 0.0081 | FAIL | 322.26 | 4 | 0 | 92.32 | 100.0 | 38.5 | 37.5 | 89 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0114 | FAIL | 306.23 | 4 | 0 | 83.7 | 105.87 | 4.4 | 157.6 | 0 | 1.0 |
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0094 | FAIL | 147.63 | 2 | 0 | 17.8 | 43.4 | 5 | 15.6 | 116 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 201.87 | 7 | 0 | 87.36 | 100.0 | 36.2 | 35.2 | 82 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 7 | 3 | 3 | 0 | 70.0% | 0.0557 | FAIL | 156.42 | 7 | 0 | 66.09 | 103.66 | 4.7 | 128.9 | 0 | 1.0 |
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0129 | FAIL | 155.93 | 3 | 0 | 29.86 | 57.53 | 5 | 24.4 | 204 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 202.13 | 7 | 0 | 87.39 | 100.0 | 36.2 | 35.2 | 82 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 7 | 3 | 3 | 0 | 70.0% | 0.0545 | FAIL | 156.19 | 7 | 0 | 66.48 | 103.71 | 4.7 | 134.5 | 0 | 1.0 |
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 8 | 2 | 2 | 0 | 80.0% | 0.0339 | FAIL | 154.77 | 5 | 0 | 45.69 | 100.0 | 4.8 | 32.5 | 287 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 202.3 | 7 | 0 | 87.43 | 100.0 | 36.2 | 35.2 | 82 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 7 | 3 | 3 | 0 | 70.0% | 0.0525 | FAIL | 159.47 | 8 | 0 | 69.49 | 105.42 | 4.7 | 134.3 | 0 | 1.0 |
| plain | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 14 | 1 | 1 | 0 | 93.3% | 0.0473 | FAIL | 154.92 | 7 | 0 | 45.54 | 94.71 | 4.93 | 33.67 | 446 | 1.0 |
| long-ssi | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 5 | 10 | 10 | 0 | 33.3% | 0.0773 | FAIL | 210.0 | 11 | 0 | 89.14 | 100.01 | 36.33 | 35.33 | 124 | 1.0 |
| dory-c2 | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 10 | 5 | 5 | 0 | 66.7% | 0.0816 | FAIL | 155.78 | 11 | 0 | 68.6 | 105.52 | 4.67 | 131.73 | 0 | 1.0 |
| plain | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0229 | FAIL | 155.37 | 5 | 0 | 19.8 | 49.15 | 5 | 15.5 | 230 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 6 | 14 | 14 | 0 | 30.0% | 0.1014 | FAIL | 220.65 | 14 | 0 | 89.89 | 100.02 | 36.85 | 35.85 | 169 | 1.0 |
| dory-c2 | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 15 | 5 | 5 | 0 | 75.0% | 0.0921 | FAIL | 158.04 | 13 | 0 | 60.26 | 103.52 | 4.75 | 115.15 | 0 | 1.0 |
| plain | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0095 | FAIL | 126.87 | 4 | 0 | 12.86 | 16.56 | 5 | 9.2 | 104 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 0 / 1 | 7 | 13 | 11 | 0 | 35.0% | 0.1601 | FAIL | 190.48 | 17 | 0 | 82.91 | 100.0 | 34 | 33.1 | 154 | 1.0 |
| dory-c2 | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 1 / 1 | 17 | 3 | 3 | 0 | 85.0% | 0.1342 | FAIL | 127.0 | 16 | 0 | 51.55 | 101.0 | 4.9 | 100.95 | 0 | 1.0 |
| plain | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 1 / 1 | 25 | 0 | 0 | 0 | 100.0% | 0.0206 | FAIL | 131.23 | 5 | 0 | 15.3 | 17.95 | 5 | 11.6 | 190 | 1.0 |
| long-ssi | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 0 / 1 | 8 | 17 | 14 | 0 | 32.0% | 0.1706 | FAIL | 205.42 | 20 | 0 | 89.34 | 100.0 | 36.16 | 35.28 | 205 | 1.0 |
| dory-c2 | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 1 / 1 | 22 | 3 | 3 | 0 | 88.0% | 0.1592 | FAIL | 132.94 | 19 | 0 | 51.97 | 101.61 | 4.88 | 101.48 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 41572.2 | 0 | 1.1 | 0.9 | 0.5 | 199 | 0.5 | 0 | 0 | 0 |  |  | 0.0 | 318.2 |
| long-ssi | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 39098.2 | 0 | 2.5 | 1.8 | 1.7 | 329 | 1.7 | 0 | 0 | 0 |  |  | 0.0 | 475.0 |
| dory-c2 | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 41146.0 | 0 | 4.4 | 2.7 | 3.8 | 464 | 3.8 | 0 | 0 | 0 |  |  | 0.0 | 515.3 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.2 | 30000.1 | 0 | 1.5 | 0.9 | 0.9 | 157 | 0.9 | 0 | 0 | 0 |  |  | 0.0 | 338.1 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 22291.7 | 0 | 1.9 | 2.1 | 1.1 | 166 | 1.1 | 0 | 0 | 0 |  |  | 0.0 | 363.3 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 28768.3 | 0 | 4.0 | 6.2 | 3.3 | 218 | 3.3 | 0 | 0 | 0 |  |  | 0.0 | 419.7 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 40402.9 | 0 | 1.8 | 0.9 | 1.2 | 258 | 1.2 | 0 | 0 | 0 |  |  | 0.0 | 399.0 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 31167.7 | 0 | 3.8 | 7.9 | 3.0 | 286 | 3.0 | 0 | 0 | 0 |  |  | 0.0 | 406.7 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 40335.2 | 0 | 5.0 | 12.6 | 4.4 | 373 | 4.4 | 0 | 0 | 0 |  |  | 0.0 | 424.4 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 52334.4 | 0 | 1.7 | 1.2 | 1.2 | 303 | 1.2 | 0 | 0 | 0 |  |  | 0.0 | 364.1 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 40039.0 | 0 | 4.7 | 10.0 | 4.0 | 363 | 4.0 | 0 | 0 | 0 |  |  | 0.0 | 392.5 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 50793.5 | 0 | 7.0 | 25.4 | 6.4 | 453 | 6.4 | 0 | 0 | 0 |  |  | 0.0 | 522.0 |
| plain | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 40664.6 | 0 | 1.8 | 0.9 | 1.2 | 261 | 1.2 | 0 | 0 | 0 |  |  | 0.0 | 378.3 |
| long-ssi | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 29999.3 | 0 | 4.9 | 13.2 | 4.1 | 319 | 4.1 | 0 | 0 | 0 |  |  | 0.0 | 433.1 |
| dory-c2 | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 40440.0 | 0 | 11.4 | 34.9 | 10.7 | 507 | 10.7 | 0 | 0 | 0 |  |  | 0.0 | 486.3 |
| plain | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 40548.2 | 0 | 1.7 | 1.4 | 1.0 | 194 | 1.0 | 0 | 0 | 0 |  |  | 0.0 | 304.2 |
| long-ssi | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 28551.1 | 0 | 5.6 | 9.9 | 4.7 | 335 | 4.7 | 0 | 0 | 0 |  |  | 0.0 | 442.1 |
| dory-c2 | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 39862.1 | 0 | 9.5 | 25.3 | 8.7 | 451 | 8.7 | 0 | 0 | 0 |  |  | 0.0 | 455.8 |
| plain | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 39724.4 | 0 | 1.8 | 1.4 | 1.1 | 185 | 1.1 | 0 | 0 | 0 |  |  | 0.0 | 297.2 |
| long-ssi | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 26458.7 | 0 | 4.3 | 10.1 | 3.4 | 270 | 3.4 | 0 | 0 | 0 |  |  | 0.0 | 365.1 |
| dory-c2 | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 39684.6 | 0 | 6.7 | 24.6 | 5.9 | 315 | 5.9 | 0 | 0 | 0 |  |  | 0.0 | 442.2 |
| plain | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 40004.8 | 0 | 2.0 | 1.5 | 1.3 | 197 | 1.3 | 0 | 0 | 0 |  |  | 0.0 | 318.9 |
| long-ssi | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 25556.6 | 0 | 7.0 | 14.0 | 6.1 | 336 | 6.1 | 0 | 0 | 0 |  |  | 0.0 | 451.0 |
| dory-c2 | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 39490.3 | 0 | 13.2 | 33.2 | 12.4 | 463 | 12.4 | 0 | 0 | 0 |  |  | 0.0 | 431.5 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.8 | 0.03333333333333333 | 70 | 13.7 | 0.5 | 0.5 | 0 | 12.8 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 50 | 11 | 0 | 0 | 0 | 10.3 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 70 | 12.6 | 1.6 | 1.6 | 0 | 10.3 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 90 | 11.8 | 0.6 | 0.6 | 0 | 10.5 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.1 | 70 | 11.4 | 0.2 | 0.2 | 0 | 10.53 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.1333333333333333 | 70 | 9.8 | 0 | 0 | 0 | 9.05 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.1666666666666667 | 70 | 8.8 | 0.25 | 0.25 | 0.05 | 7.7 | 0 | 5 |
| dory-c2 | hotspot:0.8 | 0.2 | 70 | 8.92 | 0.32 | 0.32 | 0 | 7.72 | 0 | 5 |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | none |  |
| 0.0666667 | none | none | none |

| plain: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | FAIL, 90% completed, backlog +0.0062/s |  |
| 0.0666667 | FAIL, 100% completed, backlog +0.0094/s | FAIL, 100% completed, backlog +0.0129/s | FAIL, 80% completed, backlog +0.0339/s |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | FAIL, 20% completed, backlog +0.0081/s |  |
| 0.0666667 | FAIL, 40% completed, backlog +0.0517/s | FAIL, 40% completed, backlog +0.0517/s | FAIL, 40% completed, backlog +0.0517/s |

| dory-c2: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | FAIL, 40% completed, backlog +0.0114/s |  |
| 0.0666667 | FAIL, 70% completed, backlog +0.0557/s | FAIL, 70% completed, backlog +0.0545/s | FAIL, 70% completed, backlog +0.0525/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0333333 | 0 / 1 | no feasible point |  |
| plain | 0.0666667 | 0 / 3 | no feasible point |  |
| long-ssi | 0.0333333 | 0 / 1 | no feasible point |  |
| long-ssi | 0.0666667 | 0 / 3 | no feasible point |  |
| dory-c2 | 0.0333333 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.0666667 | 0 / 3 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 50 | 0 / 1 | no feasible point |
| plain | 70 | 0 / 2 | no feasible point |
| plain | 90 | 0 / 1 | no feasible point |
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 2 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |
| dory-c2 | 50 | 0 / 1 | no feasible point |
| dory-c2 | 70 | 0 / 2 | no feasible point |
| dory-c2 | 90 | 0 / 1 | no feasible point |

Feasible range: 15 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | none |

| plain: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 93% completed, backlog +0.0473/s |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 33% completed, backlog +0.0773/s |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 67% completed, backlog +0.0816/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.1 | 0 / 1 | no feasible point |  |
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.1 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |
| dory-c2 | 70 | 0 / 1 | no feasible point |

Feasible range: 20 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.133333 | none |
| 0.166667 | none |

| plain: rate /s | 70 threads |
|---|---|
| 0.133333 | FAIL, 100% completed, backlog +0.0229/s |
| 0.166667 | FAIL, 100% completed, backlog +0.0095/s |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.133333 | FAIL, 30% completed, backlog +0.1014/s |
| 0.166667 | FAIL, 35% completed, backlog +0.1601/s |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.133333 | FAIL, 75% completed, backlog +0.0921/s |
| 0.166667 | FAIL, 85% completed, backlog +0.1342/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.133333 | 0 / 1 | no feasible point |  |
| plain | 0.166667 | 0 / 1 | no feasible point |  |
| long-ssi | 0.133333 | 0 / 1 | no feasible point |  |
| long-ssi | 0.166667 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.133333 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.166667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 0 / 2 | no feasible point |
| long-ssi | 70 | 0 / 2 | no feasible point |
| dory-c2 | 70 | 0 / 2 | no feasible point |

Feasible range: 25 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.2 | none |

| plain: rate /s | 70 threads |
|---|---|
| 0.2 | FAIL, 100% completed, backlog +0.0206/s |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.2 | FAIL, 32% completed, backlog +0.1706/s |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.2 | FAIL, 88% completed, backlog +0.1592/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.2 | 0 / 1 | no feasible point |  |
| long-ssi | 0.2 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.2 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 1 | no feasible point |
| dory-c2 | 70 | 0 / 1 | no feasible point |

Invalid runs:

- long-ssi w4-h0.8-d0-a0.166667-t70-k0.1-fake-s0-20261222T142235Z: 2 failed
- long-ssi w5-h0.8-d0-a0.2-t70-k0.1-fake-s0-20261222T143337Z: 3 failed

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
