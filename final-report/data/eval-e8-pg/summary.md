| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 281.27 | 1 | 0 | 11.51 | 14.03 | 5 | 4.9 | 9 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 2 | 8 | 8 | 0 | 20.0% | 0.0081 | FAIL | 322.26 | 4 | 0 | 92.32 | 100.0 | 38.5 | 37.5 | 89 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.03333333333333333 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0004 | pass | 281.58 | 1 | 0 | 11.91 | 14.48 | 5 | 16 | 0 | 1.0 |
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.26 | 1 | 0 | 11.51 | 14.01 | 5 | 4.6 | 6 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 201.87 | 7 | 0 | 87.36 | 100.0 | 36.2 | 35.2 | 82 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 50 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0013 | pass | 146.53 | 1 | 0 | 11.95 | 14.31 | 5 | 15.8 | 0 | 1.0 |
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.26 | 1 | 0 | 11.51 | 14.03 | 5 | 5.1 | 11 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 202.13 | 7 | 0 | 87.39 | 100.0 | 36.2 | 35.2 | 82 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 70 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0011 | pass | 146.65 | 2 | 0 | 11.93 | 14.51 | 5 | 16 | 0 | 1.0 |
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0012 | pass | 146.26 | 1 | 0 | 11.51 | 14.02 | 5 | 4.6 | 6 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 4 | 6 | 6 | 0 | 40.0% | 0.0517 | FAIL | 202.3 | 7 | 0 | 87.43 | 100.0 | 36.2 | 35.2 | 82 | 1.0 |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.06666666666666667 | 90 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | 0.0011 | pass | 146.57 | 2 | 0 | 12.68 | 15.73 | 5 | 16 | 0 | 1.0 |
| plain | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 15 | 0 | 0 | 0 | 100.0% | 0.003 | pass | 154.17 | 2 | 0 | 12.41 | 15.36 | 5 | 4.93 | 14 | 1.0 |
| long-ssi | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 5 | 10 | 10 | 0 | 33.3% | 0.0773 | FAIL | 210.0 | 11 | 0 | 89.14 | 100.01 | 36.33 | 35.33 | 124 | 1.0 |
| dory-c2 | 15 | hotspot:0.8 | 0.0 | fake | 0.1 | 70 | 1 / 1 | 15 | 0 | 0 | 0 | 100.0% | 0.0017 | pass | 154.27 | 2 | 0 | 13.04 | 17.25 | 5 | 15.87 | 0 | 1.0 |
| plain | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.002 | pass | 155.37 | 3 | 0 | 12.15 | 15.07 | 5 | 5.1 | 22 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 6 | 14 | 14 | 0 | 30.0% | 0.1014 | FAIL | 220.65 | 14 | 0 | 89.89 | 100.02 | 36.85 | 35.85 | 169 | 1.0 |
| dory-c2 | 20 | hotspot:0.8 | 0.0 | fake | 0.1333333333333333 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0004 | pass | 155.47 | 3 | 0 | 12.54 | 15.42 | 5 | 15.9 | 0 | 1.0 |
| plain | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0073 | pass | 126.88 | 3 | 0 | 12.13 | 15.07 | 5 | 4.7 | 14 | 1.0 |
| long-ssi | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 0 / 1 | 7 | 13 | 11 | 0 | 35.0% | 0.1601 | FAIL | 190.48 | 17 | 0 | 82.91 | 100.0 | 34 | 33.1 | 154 | 1.0 |
| dory-c2 | 20 | hotspot:0.8 | 0.0 | fake | 0.1666666666666667 | 70 | 1 / 1 | 20 | 0 | 0 | 0 | 100.0% | 0.0089 | FAIL | 126.98 | 3 | 0 | 12.57 | 15.37 | 5 | 15.6 | 0 | 1.0 |
| plain | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 1 / 1 | 25 | 0 | 0 | 0 | 100.0% | 0.0094 | pass | 131.24 | 4 | 0 | 12.31 | 15.59 | 5 | 4.56 | 14 | 1.0 |
| long-ssi | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 0 / 1 | 8 | 17 | 14 | 0 | 32.0% | 0.1706 | FAIL | 205.42 | 20 | 0 | 89.34 | 100.0 | 36.16 | 35.28 | 205 | 1.0 |
| dory-c2 | 25 | hotspot:0.8 | 0.0 | fake | 0.2 | 70 | 1 / 1 | 25 | 0 | 0 | 0 | 100.0% | 0.0075 | pass | 131.36 | 4 | 0 | 12.76 | 16.3 | 5 | 15.76 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 42000.0 | 0 | 1.2 | 1.2 | 0.6 | 218 | 0.6 | 0 | 0 | 0 |  |  | 0.0 | 340.3 |
| long-ssi | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.0 | 39098.2 | 0 | 2.5 | 1.8 | 1.7 | 329 | 1.7 | 0 | 0 | 0 |  |  | 0.0 | 475.0 |
| dory-c2 | hotspot:0.8 | 0.03333333333333333 | open | 70 | 0.1 | 42000.1 | 42000.0 | 0 | 1.8 | 1.3 | 1.2 | 272 | 1.2 | 0 | 0 | 0 |  |  | 0.0 | 432.2 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.3 | 29999.8 | 1 | 1.5 | 1.3 | 0.8 | 145 | 0.8 | 0 | 0 | 0 |  |  | 0.0 | 319.8 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.0 | 22291.7 | 0 | 1.9 | 2.1 | 1.1 | 166 | 1.1 | 0 | 0 | 0 |  |  | 0.0 | 363.3 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 50 | 0.1 | 30000.3 | 30000.2 | 0 | 2.1 | 1.4 | 1.4 | 200 | 1.4 | 0 | 0 | 0 |  |  | 0.0 | 406.2 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.3 | 42000.0 | 0 | 1.6 | 1.3 | 1.0 | 209 | 1.0 | 0 | 0 | 0 |  |  | 0.0 | 334.5 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.0 | 31167.7 | 0 | 3.8 | 7.9 | 3.0 | 286 | 3.0 | 0 | 0 | 0 |  |  | 0.0 | 406.7 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 70 | 0.1 | 42000.2 | 41999.9 | 0 | 7.5 | 1.9 | 6.9 | 665 | 6.9 | 0 | 0 | 0 |  |  | 0.0 | 1056.3 |
| plain | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.2 | 54000.0 | 0 | 1.6 | 1.3 | 1.0 | 257 | 1.0 | 0 | 0 | 0 |  |  | 0.0 | 318.4 |
| long-ssi | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.0 | 40039.0 | 0 | 4.7 | 10.0 | 4.0 | 363 | 4.0 | 0 | 0 | 0 |  |  | 0.0 | 392.5 |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | open | 90 | 0.1 | 54000.2 | 53999.9 | 0 | 2.0 | 1.5 | 1.5 | 277 | 1.5 | 0 | 0 | 0 |  |  | 0.0 | 344.6 |
| plain | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 40863.5 | 0 | 1.7 | 1.3 | 1.1 | 217 | 1.1 | 0 | 0 | 0 |  |  | 0.0 | 320.2 |
| long-ssi | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 29999.3 | 0 | 4.9 | 13.2 | 4.1 | 319 | 4.1 | 0 | 0 | 0 |  |  | 0.0 | 433.1 |
| dory-c2 | hotspot:0.8 | 0.1 | open | 70 | 0.1 | 42000.0 | 40837.2 | 0 | 2.0 | 1.5 | 1.4 | 222 | 1.4 | 0 | 0 | 0 |  |  | 0.0 | 331.4 |
| plain | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 40547.8 | 0 | 1.9 | 1.4 | 1.3 | 234 | 1.3 | 0 | 0 | 0 |  |  | 0.0 | 349.9 |
| long-ssi | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 28551.1 | 0 | 5.6 | 9.9 | 4.7 | 335 | 4.7 | 0 | 0 | 0 |  |  | 0.0 | 442.1 |
| dory-c2 | hotspot:0.8 | 0.1333333333333333 | open | 70 | 0.1 | 42000.0 | 40521.3 | 0 | 2.1 | 1.7 | 1.5 | 207 | 1.5 | 0 | 0 | 0 |  |  | 0.0 | 348.5 |
| plain | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 39722.1 | 0 | 2.1 | 1.5 | 1.4 | 209 | 1.4 | 0 | 0 | 0 |  |  | 0.0 | 337.8 |
| long-ssi | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 26458.7 | 0 | 4.3 | 10.1 | 3.4 | 270 | 3.4 | 0 | 0 | 0 |  |  | 0.0 | 365.1 |
| dory-c2 | hotspot:0.8 | 0.1666666666666667 | open | 70 | 0.1 | 42000.0 | 39689.5 | 0 | 2.7 | 2.9 | 2.0 | 230 | 2.0 | 0 | 0 | 0 |  |  | 0.0 | 370.0 |
| plain | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 40002.4 | 0 | 2.3 | 1.6 | 1.7 | 223 | 1.7 | 0 | 0 | 0 |  |  | 0.0 | 352.5 |
| long-ssi | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 25556.6 | 0 | 7.0 | 14.0 | 6.1 | 336 | 6.1 | 0 | 0 | 0 |  |  | 0.0 | 451.0 |
| dory-c2 | hotspot:0.8 | 0.2 | open | 70 | 0.1 | 42000.0 | 39966.4 | 0 | 2.8 | 5.7 | 2.1 | 213 | 2.1 | 0 | 0 | 0 |  |  | 0.0 | 325.8 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.8 | 0.03333333333333333 | 70 | 2.1 | 1.1 | 1.1 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 50 | 1.5 | 0.5 | 0.5 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 70 | 1.9 | 0.9 | 0.9 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.06666666666666667 | 90 | 3 | 2 | 2 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.1 | 70 | 2.13 | 1.13 | 1.13 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.1333333333333333 | 70 | 1.85 | 0.85 | 0.85 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.1666666666666667 | 70 | 1.8 | 0.8 | 0.8 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.2 | 70 | 1.4 | 0.4 | 0.4 | 0 | 0 | 0 |  |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | plain, dory-c2 |  |
| 0.0666667 | plain, dory-c2 | plain, dory-c2 | plain, dory-c2 |

| plain: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | pass, 42000 tpm |  |
| 0.0666667 | pass, 29999.8 tpm | pass, 42000 tpm | pass, 54000 tpm |

| long-ssi: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | FAIL, 20% completed, backlog +0.0081/s |  |
| 0.0666667 | FAIL, 40% completed, backlog +0.0517/s | FAIL, 40% completed, backlog +0.0517/s | FAIL, 40% completed, backlog +0.0517/s |

| dory-c2: rate /s | 50 threads | 70 threads | 90 threads |
|---|---|---|---|
| 0.0333333 |  | pass, 42000 tpm |  |
| 0.0666667 | pass, 30000.2 tpm | pass, 41999.9 tpm | pass, 53999.9 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0333333 | 1 / 1 | 42000 | 70 |
| plain | 0.0666667 | 3 / 3 | 54000 | 90 |
| long-ssi | 0.0333333 | 0 / 1 | no feasible point |  |
| long-ssi | 0.0666667 | 0 / 3 | no feasible point |  |
| dory-c2 | 0.0333333 | 1 / 1 | 42000 | 70 |
| dory-c2 | 0.0666667 | 3 / 3 | 53999.9 | 90 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 50 | 1 / 1 | 0.0666667 |
| plain | 70 | 2 / 2 | 0.0666667 |
| plain | 90 | 1 / 1 | 0.0666667 |
| long-ssi | 50 | 0 / 1 | no feasible point |
| long-ssi | 70 | 0 / 2 | no feasible point |
| long-ssi | 90 | 0 / 1 | no feasible point |
| dory-c2 | 50 | 1 / 1 | 0.0666667 |
| dory-c2 | 70 | 2 / 2 | 0.0666667 |
| dory-c2 | 90 | 1 / 1 | 0.0666667 |

Feasible range: 15 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.1 | plain, dory-c2 |

| plain: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 40863.5 tpm |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.1 | FAIL, 33% completed, backlog +0.0773/s |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.1 | pass, 40837.2 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.1 | 1 / 1 | 40863.5 | 70 |
| long-ssi | 0.1 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.1 | 1 / 1 | 40837.2 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 1 / 1 | 0.1 |
| long-ssi | 70 | 0 / 1 | no feasible point |
| dory-c2 | 70 | 1 / 1 | 0.1 |

Feasible range: 20 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.133333 | plain, dory-c2 |
| 0.166667 | plain |

| plain: rate /s | 70 threads |
|---|---|
| 0.133333 | pass, 40547.8 tpm |
| 0.166667 | pass, 39722.1 tpm |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.133333 | FAIL, 30% completed, backlog +0.1014/s |
| 0.166667 | FAIL, 35% completed, backlog +0.1601/s |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.133333 | pass, 40521.3 tpm |
| 0.166667 | FAIL, 100% completed, backlog +0.0089/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.133333 | 1 / 1 | 40547.8 | 70 |
| plain | 0.166667 | 1 / 1 | 39722.1 | 70 |
| long-ssi | 0.133333 | 0 / 1 | no feasible point |  |
| long-ssi | 0.166667 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.133333 | 1 / 1 | 40521.3 | 70 |
| dory-c2 | 0.166667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 2 / 2 | 0.166667 |
| long-ssi | 70 | 0 / 2 | no feasible point |
| dory-c2 | 70 | 1 / 2 | 0.133333 |

Feasible range: 25 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 0.1 s

| passing: rate /s | 70 threads |
|---|---|
| 0.2 | plain, dory-c2 |

| plain: rate /s | 70 threads |
|---|---|
| 0.2 | pass, 40002.4 tpm |

| long-ssi: rate /s | 70 threads |
|---|---|
| 0.2 | FAIL, 32% completed, backlog +0.1706/s |

| dory-c2: rate /s | 70 threads |
|---|---|
| 0.2 | pass, 39966.4 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.2 | 1 / 1 | 40002.4 | 70 |
| long-ssi | 0.2 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.2 | 1 / 1 | 39966.4 | 70 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 70 | 1 / 1 | 0.2 |
| long-ssi | 70 | 0 / 1 | no feasible point |
| dory-c2 | 70 | 1 / 1 | 0.2 |

Invalid runs:

- long-ssi w4-h0.8-d0-a0.166667-t70-k0.1-fake-s0-20261222T142235Z: 2 failed
- long-ssi w5-h0.8-d0-a0.2-t70-k0.1-fake-s0-20261222T143337Z: 3 failed

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 48 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
