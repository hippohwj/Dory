| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.01666666666666667 | 1500 | 1 / 1 | 1 | 9 | 9 | 0 | 10.0% | 0.0006 | FAIL | 612.45 | 2 | 0 | 97.25 | 100.0 | 40.5 | 39.5 | 95 | 1.0 |
| long-cache | 10 | hotspot:0.8 | 0.0 | fake | 0.01666666666666667 | 1500 | 1 / 1 | 2 | 8 | 8 | 0 | 20.0% | 0.0005 | FAIL | 603.19 | 2 | 0 | 91.67 | 100.0 | 4.2 | 229.6 | 572 | 1.0 |
| long-ssi | 40 | hotspot:0.8 | 0.0 | fake | 0.3333333333333333 | 1500 | 1 / 1 | 12 | 28 | 28 | 0 | 30.0% | 0.3123 | FAIL | 211.84 | 34 | 0 | 91.4 | 100.01 | 37.42 | 36.42 | 340 | 1.0 |
| long-cache | 40 | hotspot:0.8 | 0.0 | fake | 0.3333333333333333 | 1500 | 1 / 1 | 30 | 10 | 10 | 0 | 75.0% | 0.252 | FAIL | 179.94 | 29 | 1 | 64.48 | 100.0 | 4.75 | 154 | 1509 | 1.0 |
| long-ssi | 80 | hotspot:0.8 | 0.0 | fake | 0.6666666666666666 | 1500 | 1 / 1 | 17 | 63 | 63 | 0 | 21.2% | 0.6263 | FAIL | 214.3 | 67 | 2 | 92.4 | 100.01 | 37.79 | 36.8 | 692 | 1.0 |
| long-cache | 80 | hotspot:0.8 | 0.0 | fake | 0.6666666666666666 | 1500 | 1 / 1 | 40 | 40 | 40 | 0 | 50.0% | 0.5237 | FAIL | 208.84 | 58 | 5 | 75.23 | 100.16 | 4.54 | 148.49 | 2922 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1 | 1 / 1 | 34 | 86 | 86 | 0 | 28.3% | 0.8071 | FAIL | 218.01 | 88 | 3 | 80.56 | 100.02 | 32.48 | 31.49 | 876 | 1.0 |
| long-cache | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1 | 1 / 1 | 87 | 33 | 33 | 0 | 72.5% | 0.4788 | FAIL | 199.02 | 58 | 6 | 49.15 | 100.01 | 4.73 | 103.22 | 3006 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 500 | 1 / 1 | 23 | 97 | 97 | 0 | 19.2% | 0.9435 | FAIL | 218.0 | 101 | 8 | 91.9 | 100.26 | 35.73 | 34.73 | 979 | 1.0 |
| long-cache | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 500 | 1 / 1 | 50 | 70 | 70 | 0 | 41.7% | 0.8609 | FAIL | 208.0 | 95 | 9 | 79.34 | 100.44 | 4.43 | 119.71 | 3529 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1000 | 1 / 1 | 23 | 97 | 97 | 0 | 19.2% | 0.9455 | FAIL | 218.0 | 102 | 7 | 92.06 | 100.7 | 35.52 | 34.55 | 971 | 1.0 |
| long-cache | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1000 | 1 / 1 | 49 | 71 | 71 | 0 | 40.8% | 0.8733 | FAIL | 204.81 | 96 | 10 | 78.8 | 100.46 | 4.42 | 115.97 | 3416 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1500 | 1 / 1 | 21 | 99 | 99 | 0 | 17.5% | 0.9435 | FAIL | 219.0 | 101 | 6 | 93.51 | 100.33 | 36.08 | 35.12 | 991 | 1.0 |
| long-cache | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1500 | 1 / 1 | 49 | 71 | 71 | 0 | 40.8% | 0.8717 | FAIL | 216.18 | 96 | 11 | 82.24 | 100.91 | 4.42 | 118.73 | 3497 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2000 | 1 / 1 | 16 | 104 | 104 | 0 | 13.3% | 0.9435 | FAIL | 218.0 | 101 | 4 | 94.21 | 100.28 | 36.48 | 35.52 | 1005 | 1.0 |
| long-cache | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2000 | 1 / 1 | 40 | 80 | 80 | 0 | 33.3% | 0.8841 | FAIL | 214.9 | 97 | 10 | 85.1 | 100.66 | 4.33 | 117.71 | 3472 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2500 | 1 / 1 | 14 | 106 | 106 | 0 | 11.7% | 0.9455 | FAIL | 219.0 | 102 | 7 | 94.27 | 100.48 | 36.33 | 35.35 | 1002 | 1.0 |
| long-cache | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2500 | 1 / 1 | 38 | 82 | 82 | 0 | 31.7% | 0.8543 | FAIL | 213.0 | 96 | 9 | 82.58 | 100.73 | 4.33 | 118.16 | 3491 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 3000 | 1 / 1 | 14 | 106 | 106 | 0 | 11.7% | 0.9435 | FAIL | 219.0 | 102 | 6 | 94.35 | 100.55 | 36.42 | 35.45 | 1006 | 1.0 |
| long-cache | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 3000 | 1 / 1 | 30 | 90 | 90 | 0 | 25.0% | 0.8953 | FAIL | 217.67 | 98 | 5 | 87.04 | 100.61 | 4.26 | 120.67 | 3569 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 1.333333333333333 | 1500 | 1 / 1 | 23 | 137 | 137 | 0 | 14.4% | 1.2551 | FAIL | 218.5 | 135 | 12 | 94.45 | 101.04 | 32.03 | 31.08 | 1165 | 1.0 |
| long-cache | 160 | hotspot:0.8 | 0.0 | fake | 1.333333333333333 | 1500 | 1 / 1 | 51 | 109 | 109 | 0 | 31.9% | 1.211 | FAIL | 216.14 | 132 | 14 | 86.45 | 101.07 | 4.34 | 96.67 | 3790 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 1.666666666666667 | 1500 | 1 / 1 | 27 | 133 | 133 | 0 | 16.9% | 1.6663 | FAIL | 194.8 | 160 | 15 | 93.98 | 101.15 | 29.66 | 28.69 | 1064 | 1.0 |
| long-cache | 160 | hotspot:0.8 | 0.0 | fake | 1.666666666666667 | 1500 | 1 / 1 | 47 | 113 | 113 | 0 | 29.4% | 1.6356 | FAIL | 194.1 | 156 | 13 | 88.6 | 101.31 | 4.31 | 85.66 | 3349 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 2.0 | 1500 | 1 / 1 | 29 | 131 | 131 | 0 | 18.1% | 2.0 | FAIL | 179.5 | 160 | 9 | 94.48 | 100.65 | 28.62 | 27.67 | 1019 | 1.0 |
| long-cache | 160 | hotspot:0.8 | 0.0 | fake | 2.0 | 1500 | 1 / 1 | 46 | 114 | 114 | 0 | 28.7% | 1.9574 | FAIL | 179.0 | 156 | 14 | 87.42 | 100.95 | 4.33 | 78.19 | 3046 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| long-ssi | hotspot:0.8 | 0.01666666666666667 | open | 1500 | 1.0 | 90000.0 | 88169.9 | 0 | 135.6 | 659.7 | 135.0 | 3868 | 135.0 | 0 | 0 | 0 |  |  | 0.0 | 596.6 |
| long-cache | hotspot:0.8 | 0.01666666666666667 | open | 1500 | 1.0 | 90000.0 | 89523.3 | 0 | 15.9 | 19.1 | 15.5 | 2858 | 15.5 | 4 | 0 | 0 |  |  | 0.0 | 543.9 |
| long-ssi | hotspot:0.8 | 0.3333333333333333 | open | 1500 | 1.0 | 90000.0 | 50979.7 | 0 | 3088.8 | 10069.0 | 3087.9 | 12100 | 3087.9 | 0 | 0 | 0 |  |  | 0.0 | 148.0 |
| long-cache | hotspot:0.8 | 0.3333333333333333 | open | 1500 | 1.0 | 90000.0 | 60001.3 | 0 | 499.4 | 1700.0 | 498.5 | 2392 | 498.5 | 52 | 0 | 0 |  |  | 0.0 | 157.9 |
| long-ssi | hotspot:0.8 | 0.6666666666666666 | open | 1500 | 1.0 | 90000.0 | 50395.4 | 0 | 5781.9 | 18664.4 | 5780.9 | 19551 | 5780.9 | 0 | 0 | 0 |  |  | 0.0 | 292.1 |
| long-cache | hotspot:0.8 | 0.6666666666666666 | open | 1500 | 1.0 | 90000.0 | 51681.0 | 0 | 7873.7 | 19044.6 | 7872.4 | 22687 | 7872.4 | 102 | 0 | 0 |  |  | 0.0 | 295.9 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1 | 1.0 | 60.0 | 33.0 | 0 | 1.5 | 2.3 | 0.3 | 0 | 0.3 | 0 | 0 | 0 |  |  | 0.0 | 1.1 |
| long-cache | hotspot:0.8 | 1.0 | open | 1 | 1.0 | 60.0 | 16.0 | 0 | 224.4 | 356.6 | 0.3 | 0 | 0.3 | 67 | 0 | 0 |  |  | 0.0 | 1.0 |
| long-ssi | hotspot:0.8 | 1.0 | open | 500 | 1.0 | 30000.0 | 16512.4 | 0 | 1.2 | 2.0 | 0.3 | 41 | 0.3 | 0 | 0 | 0 |  |  | 0.0 | 89.0 |
| long-cache | hotspot:0.8 | 1.0 | open | 500 | 1.0 | 30000.0 | 17287.1 | 0 | 3.8 | 1.8 | 2.5 | 40 | 2.5 | 65 | 0 | 0 |  |  | 0.0 | 94.7 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1000 | 1.0 | 60000.0 | 33024.3 | 0 | 16.5 | 75.4 | 15.6 | 593 | 15.6 | 0 | 0 | 0 |  |  | 0.0 | 175.5 |
| long-cache | hotspot:0.8 | 1.0 | open | 1000 | 1.0 | 60000.0 | 35132.7 | 0 | 26.7 | 135.1 | 25.5 | 774 | 25.5 | 65 | 0 | 0 |  |  | 0.0 | 140.6 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1500 | 1.0 | 90000.0 | 49310.2 | 0 | 7154.0 | 22674.0 | 7153.0 | 22995 | 7153.0 | 0 | 0 | 0 |  |  | 0.0 | 393.2 |
| long-cache | hotspot:0.8 | 1.0 | open | 1500 | 1.0 | 90000.0 | 49936.9 | 0 | 6201.2 | 19766.3 | 6200.1 | 21533 | 6200.1 | 67 | 0 | 0 |  |  | 0.0 | 284.7 |
| long-ssi | hotspot:0.8 | 1.0 | open | 2000 | 1.0 | 120000.0 | 66050.3 | 0 | 26145.1 | 65890.2 | 26144.0 | 70252 | 26144.0 | 0 | 0 | 0 |  |  | 0.0 | 269.7 |
| long-cache | hotspot:0.8 | 1.0 | open | 2000 | 1.0 | 120000.0 | 66987.1 | 0 | 23231.5 | 49784.2 | 23230.5 | 70774 | 23230.5 | 62 | 0 | 0 |  |  | 0.0 | 472.4 |
| long-ssi | hotspot:0.8 | 1.0 | open | 2500 | 1.0 | 150000.0 | 79014.6 | 11509 | 44531.0 | 102273.6 | 44530.1 | 118744 | 42241.0 | 0 | 0 | 0 |  |  | 0.0 | 407.3 |
| long-cache | hotspot:0.8 | 1.0 | open | 2500 | 1.0 | 150000.0 | 84475.2 | 0 | 39559.2 | 72566.1 | 39558.3 | 124136 | 39558.3 | 86 | 0 | 0 |  |  | 0.0 | 420.0 |
| long-ssi | hotspot:0.8 | 1.0 | open | 3000 | 1.0 | 180000.0 | 82665.7 | 57850 | 57776.1 | 120209.6 | 57775.4 | 165282 | 47558.2 | 0 | 0 | 0 |  |  | 0.0 | 404.1 |
| long-cache | hotspot:0.8 | 1.0 | open | 3000 | 1.0 | 180000.0 | 99214.9 | 0 | 47788.9 | 84673.2 | 47788.1 | 166312 | 47788.1 | 50 | 0 | 0 |  |  | 0.0 | 480.4 |
| long-ssi | hotspot:0.8 | 1.333333333333333 | open | 1500 | 1.0 | 90000.0 | 49422.5 | 0 | 10312.9 | 33677.9 | 10311.8 | 30189 | 10311.8 | 0 | 0 | 0 |  |  | 0.0 | 240.9 |
| long-cache | hotspot:0.8 | 1.333333333333333 | open | 1500 | 1.0 | 90000.0 | 49947.5 | 0 | 9977.3 | 26600.0 | 9976.2 | 28780 | 9976.2 | 58 | 0 | 0 |  |  | 0.0 | 276.9 |
| long-ssi | hotspot:0.8 | 1.666666666666667 | open | 1500 | 1.0 | 90000.0 | 44347.2 | 0 | 10682.2 | 34495.6 | 10681.2 | 28897 | 10681.2 | 0 | 0 | 0 |  |  | 0.0 | 314.2 |
| long-cache | hotspot:0.8 | 1.666666666666667 | open | 1500 | 1.0 | 90000.0 | 44502.1 | 0 | 9638.6 | 26577.2 | 9637.5 | 25664 | 9637.5 | 21 | 0 | 0 |  |  | 0.0 | 210.4 |
| long-ssi | hotspot:0.8 | 2.0 | open | 1500 | 1.0 | 90000.0 | 40106.2 | 0 | 6821.6 | 24460.1 | 6820.5 | 20106 | 6820.5 | 0 | 0 | 0 |  |  | 0.0 | 188.6 |
| long-cache | hotspot:0.8 | 2.0 | open | 1500 | 1.0 | 90000.0 | 40212.0 | 0 | 7067.3 | 21416.5 | 7066.3 | 19613 | 7066.3 | 22 | 0 | 0 |  |  | 0.0 | 216.5 |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.0166667 | none |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.0166667 | FAIL, 10% completed, backlog +0.0006/s |

| long-cache: rate /s | 1500 threads |
|---|---|
| 0.0166667 | FAIL, 20% completed, backlog +0.0005/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.0166667 | 0 / 1 | no feasible point |  |
| long-cache | 0.0166667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1500 | 0 / 1 | no feasible point |
| long-cache | 1500 | 0 / 1 | no feasible point |

Feasible range: 40 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.333333 | none |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.333333 | FAIL, 30% completed, backlog +0.3123/s |

| long-cache: rate /s | 1500 threads |
|---|---|
| 0.333333 | FAIL, 75% completed, backlog +0.252/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.333333 | 0 / 1 | no feasible point |  |
| long-cache | 0.333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1500 | 0 / 1 | no feasible point |
| long-cache | 1500 | 0 / 1 | no feasible point |

Feasible range: 80 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.666667 | none |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.666667 | FAIL, 21% completed, backlog +0.6263/s |

| long-cache: rate /s | 1500 threads |
|---|---|
| 0.666667 | FAIL, 50% completed, backlog +0.5237/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 0.666667 | 0 / 1 | no feasible point |  |
| long-cache | 0.666667 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1500 | 0 / 1 | no feasible point |
| long-cache | 1500 | 0 / 1 | no feasible point |

Feasible range: 120 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | none | none | none | none | none | none | none |

| long-ssi: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | FAIL, 28% completed, backlog +0.8071/s | FAIL, 19% completed, backlog +0.9435/s | FAIL, 19% completed, backlog +0.9455/s | FAIL, 18% completed, backlog +0.9435/s | FAIL, 13% completed, backlog +0.9435/s | FAIL, 12% completed, backlog +0.9455/s | FAIL, 12% completed, backlog +0.9435/s |

| long-cache: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | FAIL, 72% completed, backlog +0.4788/s | FAIL, 42% completed, backlog +0.8609/s | FAIL, 41% completed, backlog +0.8733/s | FAIL, 41% completed, backlog +0.8717/s | FAIL, 33% completed, backlog +0.8841/s | FAIL, 32% completed, backlog +0.8543/s | FAIL, 25% completed, backlog +0.8953/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1 | 0 / 7 | no feasible point |  |
| long-cache | 1 | 0 / 7 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1 | 0 / 1 | no feasible point |
| long-ssi | 500 | 0 / 1 | no feasible point |
| long-ssi | 1000 | 0 / 1 | no feasible point |
| long-ssi | 1500 | 0 / 1 | no feasible point |
| long-ssi | 2000 | 0 / 1 | no feasible point |
| long-ssi | 2500 | 0 / 1 | no feasible point |
| long-ssi | 3000 | 0 / 1 | no feasible point |
| long-cache | 1 | 0 / 1 | no feasible point |
| long-cache | 500 | 0 / 1 | no feasible point |
| long-cache | 1000 | 0 / 1 | no feasible point |
| long-cache | 1500 | 0 / 1 | no feasible point |
| long-cache | 2000 | 0 / 1 | no feasible point |
| long-cache | 2500 | 0 / 1 | no feasible point |
| long-cache | 3000 | 0 / 1 | no feasible point |

Feasible range: 160 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 1.33333 | none |
| 1.66667 | none |
| 2 | none |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 1.33333 | FAIL, 14% completed, backlog +1.2551/s |
| 1.66667 | FAIL, 17% completed, backlog +1.6663/s |
| 2 | FAIL, 18% completed, backlog +2/s |

| long-cache: rate /s | 1500 threads |
|---|---|
| 1.33333 | FAIL, 32% completed, backlog +1.211/s |
| 1.66667 | FAIL, 29% completed, backlog +1.6356/s |
| 2 | FAIL, 29% completed, backlog +1.9574/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| long-ssi | 1.33333 | 0 / 1 | no feasible point |  |
| long-ssi | 1.66667 | 0 / 1 | no feasible point |  |
| long-ssi | 2 | 0 / 1 | no feasible point |  |
| long-cache | 1.33333 | 0 / 1 | no feasible point |  |
| long-cache | 1.66667 | 0 / 1 | no feasible point |  |
| long-cache | 2 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| long-ssi | 1500 | 0 / 3 | no feasible point |
| long-cache | 1500 | 0 / 3 | no feasible point |

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
