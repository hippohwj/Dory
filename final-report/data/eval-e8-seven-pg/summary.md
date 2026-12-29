| method | requests | policy | d | llm | rate /s | OLTP threads | valid / runs | booked | not booked | timed out | agent errors | completed | backlog /s | pass | batch s | in flight max | waited | latency avg s | p95 s | reasoning / req | db steps / req | 40001s | consistent |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | 10 | hotspot:0.8 | 0.0 | fake | 0.01666666666666667 | 1500 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0 | pass | 551.26 | 1 | 0 | 11.51 | 14.03 | 5 | 5.1 | 11 | 1.0 |
| long-ssi | 10 | hotspot:0.8 | 0.0 | fake | 0.01666666666666667 | 1500 | 1 / 1 | 0 | 10 | 10 | 0 | 0.0% | 0.0006 | FAIL | 640.01 | 2 | 0 | 100.01 | 100.01 | 40.6 | 39.6 | 94 |  |
| dory-c2 | 10 | hotspot:0.8 | 0.0 | fake | 0.01666666666666667 | 1500 | 1 / 1 | 10 | 0 | 0 | 0 | 100.0% | -0.0002 | pass | 563.37 | 1 | 0 | 13.66 | 20.08 | 5 | 16 | 0 | 1.0 |
| plain | 40 | hotspot:0.8 | 0.0 | fake | 0.3333333333333333 | 1500 | 1 / 1 | 40 | 0 | 0 | 0 | 100.0% | 0.0143 | pass | 129.75 | 5 | 0 | 12.13 | 15.12 | 5 | 4.72 | 29 | 1.0 |
| long-ssi | 40 | hotspot:0.8 | 0.0 | fake | 0.3333333333333333 | 1500 | 1 / 1 | 5 | 35 | 35 | 0 | 12.5% | 0.3123 | FAIL | 216.3 | 34 | 0 | 96.62 | 100.26 | 38.7 | 37.73 | 374 | 1.0 |
| dory-c2 | 40 | hotspot:0.8 | 0.0 | fake | 0.3333333333333333 | 1500 | 1 / 1 | 40 | 0 | 0 | 0 | 100.0% | 0.0207 | FAIL | 129.85 | 6 | 0 | 12.93 | 17.54 | 5 | 15.8 | 0 | 1.0 |
| plain | 80 | hotspot:0.8 | 0.0 | fake | 0.6666666666666666 | 1500 | 1 / 1 | 80 | 0 | 0 | 0 | 100.0% | 0.0243 | pass | 131.48 | 10 | 0 | 12.21 | 15.12 | 5 | 4.71 | 57 | 1.0 |
| long-ssi | 80 | hotspot:0.8 | 0.0 | fake | 0.6666666666666666 | 1500 | 0 / 1 | 11 | 69 | 59 | 0 | 13.8% | 0.6263 | FAIL | 217.0 | 68 | 2 | 88.29 | 100.13 | 35.11 | 34.29 | 683 | 1.0 |
| dory-c2 | 80 | hotspot:0.8 | 0.0 | fake | 0.6666666666666666 | 1500 | 1 / 1 | 80 | 0 | 0 | 0 | 100.0% | 0.0333 | pass | 131.59 | 12 | 0 | 13.13 | 16.58 | 5 | 15.57 | 0 | 1.0 |
| plain | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0406 | pass | 133.15 | 15 | 0 | 12.22 | 15.11 | 5 | 4 | 0 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1 | 1 / 1 | 33 | 87 | 87 | 0 | 27.5% | 0.8086 | FAIL | 219.0 | 88 | 4 | 80.68 | 100.11 | 31.99 | 31.02 | 861 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0398 | pass | 133.3 | 15 | 0 | 12.39 | 15.33 | 5 | 14.18 | 0 | 1.0 |
| plain | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0406 | pass | 133.16 | 14 | 2 | 12.22 | 15.18 | 5 | 4.11 | 13 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 500 | 1 / 1 | 23 | 97 | 97 | 0 | 19.2% | 0.9435 | FAIL | 218.01 | 101 | 7 | 92.26 | 100.34 | 35.95 | 34.97 | 993 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.041 | pass | 133.27 | 15 | 1 | 12.58 | 15.78 | 5 | 15.5 | 0 | 1.0 |
| plain | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0406 | pass | 133.15 | 15 | 1 | 12.23 | 15.16 | 5 | 4.42 | 50 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1000 | 0 / 1 | 21 | 99 | 74 | 0 | 17.5% | 0.815 | FAIL | 219.0 | 92 | 5 | 81.8 | 100.24 | 31.85 | 31.07 | 929 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0397 | pass | 133.29 | 15 | 2 | 12.72 | 15.74 | 5 | 15.6 | 0 | 1.0 |
| plain | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0406 | pass | 133.16 | 15 | 0 | 12.21 | 15.17 | 5 | 4.66 | 79 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1500 | 0 / 1 | 17 | 103 | 80 | 0 | 14.2% | 0.8713 | FAIL | 219.0 | 94 | 3 | 85.0 | 100.19 | 33.82 | 33.02 | 994 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 1500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.051 | FAIL | 133.27 | 17 | 0 | 13.33 | 17.85 | 5 | 15.7 | 0 | 1.0 |
| plain | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0406 | pass | 133.16 | 15 | 1 | 12.23 | 15.17 | 5 | 5.02 | 122 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2000 | 0 / 1 | 15 | 105 | 78 | 0 | 12.5% | 0.9435 | FAIL | 219.0 | 101 | 5 | 83.59 | 100.25 | 32.37 | 31.64 | 1013 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0448 | pass | 139.26 | 17 | 0 | 13.51 | 17.37 | 5 | 15.8 | 0 | 1.0 |
| plain | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0406 | pass | 133.16 | 15 | 1 | 12.23 | 15.14 | 5 | 5.37 | 164 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2500 | 0 / 1 | 15 | 105 | 75 | 0 | 12.5% | 0.9455 | FAIL | 218.01 | 103 | 11 | 82.11 | 101.2 | 30.75 | 30.05 | 977 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 2500 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0409 | pass | 153.54 | 17 | 0 | 13.86 | 20.03 | 5 | 16.08 | 0 | 1.0 |
| plain | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 3000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0406 | pass | 133.16 | 15 | 2 | 12.24 | 15.17 | 5 | 4.97 | 117 | 1.0 |
| long-ssi | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 3000 | 0 / 1 | 15 | 105 | 85 | 0 | 12.5% | 0.9451 | FAIL | 218.01 | 102 | 6 | 87.29 | 100.41 | 33.64 | 32.85 | 1058 | 1.0 |
| dory-c2 | 120 | hotspot:0.8 | 0.0 | fake | 1.0 | 3000 | 1 / 1 | 120 | 0 | 0 | 0 | 100.0% | 0.0482 | pass | 133.67 | 16 | 2 | 13.31 | 16.62 | 5 | 15.8 | 0 | 1.0 |
| plain | 160 | hotspot:0.8 | 0.0 | fake | 1.333333333333333 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.0537 | pass | 131.78 | 20 | 0 | 12.16 | 15.11 | 5 | 4.79 | 126 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 1.333333333333333 | 1500 | 0 / 1 | 20 | 140 | 97 | 0 | 12.5% | 1.1824 | FAIL | 218.51 | 132 | 16 | 80.83 | 102.46 | 26.81 | 26.18 | 1061 | 1.0 |
| dory-c2 | 160 | hotspot:0.8 | 0.0 | fake | 1.333333333333333 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.0692 | FAIL | 131.87 | 23 | 2 | 13.7 | 18.93 | 5 | 15.71 | 0 | 1.0 |
| plain | 160 | hotspot:0.8 | 0.0 | fake | 1.666666666666667 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.1023 | FAIL | 108.07 | 24 | 1 | 12.17 | 15.09 | 5 | 4.72 | 115 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 1.666666666666667 | 1500 | 0 / 1 | 27 | 133 | 86 | 0 | 16.9% | 1.3149 | FAIL | 195.4 | 132 | 10 | 75.63 | 100.63 | 26.93 | 26.27 | 1050 | 1.0 |
| dory-c2 | 160 | hotspot:0.8 | 0.0 | fake | 1.666666666666667 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.1414 | FAIL | 108.2 | 28 | 3 | 13.54 | 19.01 | 5 | 15.94 | 0 | 1.0 |
| plain | 160 | hotspot:0.8 | 0.0 | fake | 2.0 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.1771 | FAIL | 92.27 | 28 | 0 | 12.17 | 15.11 | 5 | 4.8 | 128 | 1.0 |
| long-ssi | 160 | hotspot:0.8 | 0.0 | fake | 2.0 | 1500 | 0 / 1 | 29 | 131 | 70 | 0 | 18.1% | 1.7141 | FAIL | 179.0 | 127 | 9 | 71.37 | 100.06 | 25.31 | 24.71 | 962 | 1.0 |
| dory-c2 | 160 | hotspot:0.8 | 0.0 | fake | 2.0 | 1500 | 1 / 1 | 160 | 0 | 0 | 0 | 100.0% | 0.2462 | FAIL | 92.44 | 33 | 4 | 14.2 | 20.01 | 5 | 15.93 | 0 | 1.0 |

| method | policy | rate /s | loop | threads | think | offered tpm | done tpm | unfinished | latency avg ms | p95 ms | queue avg ms | queue max | row wait avg ms | failed | skipped | stale fare | E avg | E max | hot λd | lag max ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| plain | hotspot:0.8 | 0.01666666666666667 | open | 1500 | 1.0 | 90000.0 | 89999.5 | 0 | 13.5 | 20.0 | 12.9 | 1377 | 12.9 | 0 | 0 | 0 |  |  | 0.0 | 969.0 |
| long-ssi | hotspot:0.8 | 0.01666666666666667 | open | 1500 | 1.0 | 90000.0 | 81890.2 | 26309 | 27080.5 | 60205.8 | 27079.6 | 84738 | 26396.5 | 0 | 0 | 0 |  |  | 0.0 | 1443.6 |
| dory-c2 | hotspot:0.8 | 0.01666666666666667 | open | 1500 | 1.0 | 90000.0 | 89999.1 | 0 | 12.0 | 19.6 | 11.5 | 1487 | 11.5 | 0 | 0 | 0 |  |  | 0.0 | 1054.8 |
| plain | hotspot:0.8 | 0.3333333333333333 | open | 1500 | 1.0 | 90000.0 | 83236.5 | 0 | 7.4 | 38.9 | 6.8 | 604 | 6.8 | 0 | 0 | 0 |  |  | 0.0 | 393.2 |
| long-ssi | hotspot:0.8 | 0.3333333333333333 | open | 1500 | 1.0 | 90000.0 | 49929.4 | 0 | 23331.8 | 67497.2 | 23329.7 | 50224 | 23329.7 | 0 | 0 | 0 |  |  | 0.0 | 514.7 |
| dory-c2 | hotspot:0.8 | 0.3333333333333333 | open | 1500 | 1.0 | 90000.0 | 83163.4 | 0 | 14.2 | 72.5 | 13.5 | 731 | 13.5 | 0 | 0 | 0 |  |  | 0.0 | 419.2 |
| plain | hotspot:0.8 | 0.6666666666666666 | open | 1500 | 1.0 | 90000.0 | 82139.1 | 0 | 13.3 | 55.9 | 12.7 | 755 | 12.7 | 0 | 0 | 0 |  |  | 0.0 | 444.1 |
| long-ssi | hotspot:0.8 | 0.6666666666666666 | open | 1500 | 1.0 | 90000.0 | 49766.3 | 0 | 33870.0 | 88574.6 | 33866.7 | 61009 | 33866.7 | 0 | 0 | 0 |  |  | 0.0 | 428.8 |
| dory-c2 | hotspot:0.8 | 0.6666666666666666 | open | 1500 | 1.0 | 90000.0 | 82066.0 | 0 | 13.3 | 79.5 | 12.6 | 586 | 12.6 | 0 | 0 | 0 |  |  | 0.0 | 352.4 |
| plain | hotspot:0.8 | 1.0 | open | 1 | 1.0 | 60.0 | 54.1 | 0 | 2.1 | 3.6 | 0.4 | 0 | 0.4 | 0 | 0 | 0 |  |  | 0.0 | 0.8 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1 | 1.0 | 60.0 | 32.9 | 0 | 2.0 | 3.9 | 0.3 | 0 | 0.3 | 0 | 0 | 0 |  |  | 0.0 | 1.5 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 1 | 1.0 | 60.0 | 54.0 | 0 | 5.3 | 4.9 | 0.4 | 0 | 0.4 | 0 | 0 | 0 |  |  | 0.0 | 1.5 |
| plain | hotspot:0.8 | 1.0 | open | 500 | 1.0 | 30000.0 | 27032.0 | 0 | 2.6 | 4.2 | 1.7 | 44 | 1.7 | 0 | 0 | 0 |  |  | 0.0 | 9.0 |
| long-ssi | hotspot:0.8 | 1.0 | open | 500 | 1.0 | 30000.0 | 16512.4 | 0 | 18.5 | 113.0 | 16.8 | 239 | 16.8 | 0 | 0 | 0 |  |  | 0.0 | 9.7 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 500 | 1.0 | 30000.0 | 27011.0 | 0 | 5.6 | 37.7 | 4.7 | 109 | 4.7 | 0 | 0 | 0 |  |  | 0.0 | 10.9 |
| plain | hotspot:0.8 | 1.0 | open | 1000 | 1.0 | 60000.0 | 54067.2 | 0 | 5.9 | 32.1 | 5.1 | 392 | 5.1 | 0 | 0 | 0 |  |  | 0.0 | 390.9 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1000 | 1.0 | 60000.0 | 32874.2 | 0 | 7410.2 | 29167.1 | 7406.7 | 16500 | 7406.7 | 0 | 0 | 0 |  |  | 0.0 | 357.4 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 1000 | 1.0 | 60000.0 | 54011.7 | 0 | 12.7 | 74.3 | 11.9 | 480 | 11.9 | 0 | 0 | 0 |  |  | 0.0 | 486.3 |
| plain | hotspot:0.8 | 1.0 | open | 1500 | 1.0 | 90000.0 | 81098.6 | 0 | 9.3 | 57.0 | 8.7 | 471 | 8.7 | 0 | 0 | 0 |  |  | 0.0 | 305.9 |
| long-ssi | hotspot:0.8 | 1.0 | open | 1500 | 1.0 | 90000.0 | 49311.0 | 0 | 23358.2 | 68102.6 | 23356.3 | 48400 | 23356.3 | 0 | 0 | 0 |  |  | 0.0 | 370.1 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 1500 | 1.0 | 90000.0 | 81032.2 | 0 | 27.3 | 129.8 | 26.6 | 785 | 26.6 | 0 | 0 | 0 |  |  | 0.0 | 400.6 |
| plain | hotspot:0.8 | 1.0 | open | 2000 | 1.0 | 120000.0 | 108132.3 | 0 | 6367.6 | 14735.7 | 6366.7 | 24646 | 6366.7 | 0 | 0 | 0 |  |  | 0.0 | 522.8 |
| long-ssi | hotspot:0.8 | 1.0 | open | 2000 | 1.0 | 120000.0 | 56849.7 | 32341 | 54575.0 | 117194.8 | 54572.9 | 102733 | 46073.5 | 0 | 0 | 0 |  |  | 0.0 | 528.7 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 2000 | 1.0 | 120000.0 | 103395.3 | 0 | 8675.1 | 19957.5 | 8674.2 | 32672 | 8674.2 | 0 | 0 | 0 |  |  | 0.0 | 523.1 |
| plain | hotspot:0.8 | 1.0 | open | 2500 | 1.0 | 150000.0 | 104876.3 | 66649 | 21575.8 | 46286.7 | 21575.0 | 91753 | 19204.9 | 0 | 0 | 0 |  |  | 0.0 | 728.0 |
| long-ssi | hotspot:0.8 | 1.0 | open | 2500 | 1.0 | 150000.0 | 57653.2 | 90125 | 73063.4 | 140031.0 | 73061.7 | 160353 | 52649.4 | 0 | 0 | 0 |  |  | 0.0 | 740.2 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 2500 | 1.0 | 150000.0 | 102767.2 | 36609 | 28120.6 | 52139.6 | 28119.7 | 102077 | 26088.9 | 0 | 0 | 0 |  |  | 0.0 | 577.8 |
| plain | hotspot:0.8 | 1.0 | open | 3000 | 1.0 | 180000.0 | 100793.2 | 135243 | 32534.8 | 68489.7 | 32534.0 | 162008 | 27185.0 | 0 | 0 | 0 |  |  | 0.0 | 526.9 |
| long-ssi | hotspot:0.8 | 1.0 | open | 3000 | 1.0 | 180000.0 | 58866.2 | 145456 | 84500.5 | 155162.6 | 84498.9 | 211468 | 54732.1 | 0 | 0 | 0 |  |  | 0.0 | 631.6 |
| dory-c2 | hotspot:0.8 | 1.0 | open | 3000 | 1.0 | 180000.0 | 98406.7 | 139418 | 33027.9 | 69852.7 | 33027.0 | 164343 | 26842.9 | 0 | 0 | 0 |  |  | 0.0 | 474.0 |
| plain | hotspot:0.8 | 1.333333333333333 | open | 1500 | 1.0 | 90000.0 | 81945.1 | 0 | 15.4 | 71.8 | 14.7 | 539 | 14.7 | 0 | 0 | 0 |  |  | 0.0 | 315.6 |
| long-ssi | hotspot:0.8 | 1.333333333333333 | open | 1500 | 1.0 | 90000.0 | 47305.9 | 7674 | 46919.9 | 104867.4 | 46914.2 | 72902 | 44475.7 | 0 | 0 | 0 |  |  | 0.0 | 461.6 |
| dory-c2 | hotspot:0.8 | 1.333333333333333 | open | 1500 | 1.0 | 90000.0 | 81891.0 | 0 | 114.6 | 537.6 | 113.7 | 1524 | 113.7 | 0 | 0 | 0 |  |  | 0.0 | 368.8 |
| plain | hotspot:0.8 | 1.666666666666667 | open | 1500 | 1.0 | 90000.0 | 79936.5 | 0 | 53.0 | 409.7 | 52.3 | 733 | 52.3 | 0 | 0 | 0 |  |  | 0.0 | 426.5 |
| long-ssi | hotspot:0.8 | 1.666666666666667 | open | 1500 | 1.0 | 90000.0 | 44212.1 | 0 | 38010.3 | 96645.9 | 38006.6 | 53358 | 38006.6 | 0 | 0 | 0 |  |  | 0.0 | 463.0 |
| dory-c2 | hotspot:0.8 | 1.666666666666667 | open | 1500 | 1.0 | 90000.0 | 79840.2 | 0 | 207.8 | 809.9 | 207.0 | 1351 | 207.0 | 0 | 0 | 0 |  |  | 0.0 | 406.4 |
| plain | hotspot:0.8 | 2.0 | open | 1500 | 1.0 | 90000.0 | 78022.7 | 0 | 35.7 | 203.7 | 35.0 | 586 | 35.0 | 0 | 0 | 0 |  |  | 0.0 | 317.4 |
| long-ssi | hotspot:0.8 | 2.0 | open | 1500 | 1.0 | 90000.0 | 40218.7 | 0 | 28169.6 | 82264.2 | 28165.2 | 41282 | 28165.2 | 0 | 0 | 0 |  |  | 0.0 | 385.6 |
| dory-c2 | hotspot:0.8 | 2.0 | open | 1500 | 1.0 | 90000.0 | 77873.7 | 0 | 266.4 | 927.7 | 265.6 | 1628 | 265.6 | 0 | 0 | 0 |  |  | 0.0 | 354.6 |

| method | policy | rate /s | OLTP threads | validates / req | conflicts / req | unchanged | deviations / req | repairs / req | reused / req | max step executions |
|---|---|---|---|---|---|---|---|---|---|---|
| dory-c2 | hotspot:0.8 | 0.01666666666666667 | 1500 | 4.6 | 3.6 | 3.6 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.3333333333333333 | 1500 | 1.9 | 0.9 | 0.9 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 0.6666666666666666 | 1500 | 1.94 | 0.94 | 0.94 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 500 | 1.16 | 0.16 | 0.16 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 1000 | 1.45 | 0.45 | 0.45 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 1500 | 1.81 | 0.81 | 0.81 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 2000 | 2 | 1 | 1 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 2500 | 2.02 | 1.02 | 1.02 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.0 | 3000 | 2 | 1 | 1 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.333333333333333 | 1500 | 1.88 | 0.88 | 0.88 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 1.666666666666667 | 1500 | 1.91 | 0.91 | 0.91 | 0 | 0 | 0 |  |
| dory-c2 | hotspot:0.8 | 2.0 | 1500 | 1.61 | 0.61 | 0.61 | 0 | 0 | 0 |  |

Feasible range: 10 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.0166667 | plain, dory-c2 |

| plain: rate /s | 1500 threads |
|---|---|
| 0.0166667 | pass, 89999.5 tpm |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.0166667 | FAIL, 0% completed, backlog +0.0006/s |

| dory-c2: rate /s | 1500 threads |
|---|---|
| 0.0166667 | pass, 89999.1 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.0166667 | 1 / 1 | 89999.5 | 1500 |
| long-ssi | 0.0166667 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.0166667 | 1 / 1 | 89999.1 | 1500 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 1500 | 1 / 1 | 0.0166667 |
| long-ssi | 1500 | 0 / 1 | no feasible point |
| dory-c2 | 1500 | 1 / 1 | 0.0166667 |

Feasible range: 40 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.333333 | plain |

| plain: rate /s | 1500 threads |
|---|---|
| 0.333333 | pass, 83236.5 tpm |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.333333 | FAIL, 12% completed, backlog +0.3123/s |

| dory-c2: rate /s | 1500 threads |
|---|---|
| 0.333333 | FAIL, 100% completed, backlog +0.0207/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.333333 | 1 / 1 | 83236.5 | 1500 |
| long-ssi | 0.333333 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.333333 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 1500 | 1 / 1 | 0.333333 |
| long-ssi | 1500 | 0 / 1 | no feasible point |
| dory-c2 | 1500 | 0 / 1 | no feasible point |

Feasible range: 80 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 0.666667 | plain, dory-c2 |

| plain: rate /s | 1500 threads |
|---|---|
| 0.666667 | pass, 82139.1 tpm |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 0.666667 | FAIL, 14% completed, backlog +0.6263/s |

| dory-c2: rate /s | 1500 threads |
|---|---|
| 0.666667 | pass, 82066 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 0.666667 | 1 / 1 | 82139.1 | 1500 |
| long-ssi | 0.666667 | 0 / 1 | no feasible point |  |
| dory-c2 | 0.666667 | 1 / 1 | 82066 | 1500 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 1500 | 1 / 1 | 0.666667 |
| long-ssi | 1500 | 0 / 1 | no feasible point |
| dory-c2 | 1500 | 1 / 1 | 0.666667 |

Feasible range: 120 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | plain, dory-c2 | plain, dory-c2 | plain, dory-c2 | plain | plain, dory-c2 | plain, dory-c2 | plain, dory-c2 |

| plain: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | pass, 54.1 tpm | pass, 27032 tpm | pass, 54067.2 tpm | pass, 81098.6 tpm | pass, 108132 tpm | pass, 104876 tpm | pass, 100793 tpm |

| long-ssi: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | FAIL, 28% completed, backlog +0.8086/s | FAIL, 19% completed, backlog +0.9435/s | FAIL, 18% completed, backlog +0.815/s | FAIL, 14% completed, backlog +0.8713/s | FAIL, 12% completed, backlog +0.9435/s | FAIL, 12% completed, backlog +0.9455/s | FAIL, 12% completed, backlog +0.9451/s |

| dory-c2: rate /s | 1 thread | 500 threads | 1000 threads | 1500 threads | 2000 threads | 2500 threads | 3000 threads |
|---|---|---|---|---|---|---|---|
| 1 | pass, 54 tpm | pass, 27011 tpm | pass, 54011.7 tpm | FAIL, 100% completed, backlog +0.051/s | pass, 103395 tpm | pass, 102767 tpm | pass, 98406.7 tpm |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 1 | 7 / 7 | 108132 | 2000 |
| long-ssi | 1 | 0 / 7 | no feasible point |  |
| dory-c2 | 1 | 6 / 7 | 103395 | 2000 |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 1 | 1 / 1 | 1 |
| plain | 500 | 1 / 1 | 1 |
| plain | 1000 | 1 / 1 | 1 |
| plain | 1500 | 1 / 1 | 1 |
| plain | 2000 | 1 / 1 | 1 |
| plain | 2500 | 1 / 1 | 1 |
| plain | 3000 | 1 / 1 | 1 |
| long-ssi | 1 | 0 / 1 | no feasible point |
| long-ssi | 500 | 0 / 1 | no feasible point |
| long-ssi | 1000 | 0 / 1 | no feasible point |
| long-ssi | 1500 | 0 / 1 | no feasible point |
| long-ssi | 2000 | 0 / 1 | no feasible point |
| long-ssi | 2500 | 0 / 1 | no feasible point |
| long-ssi | 3000 | 0 / 1 | no feasible point |
| dory-c2 | 1 | 1 / 1 | 1 |
| dory-c2 | 500 | 1 / 1 | 1 |
| dory-c2 | 1000 | 1 / 1 | 1 |
| dory-c2 | 1500 | 0 / 1 | no feasible point |
| dory-c2 | 2000 | 1 / 1 | 1 |
| dory-c2 | 2500 | 1 / 1 | 1 |
| dory-c2 | 3000 | 1 / 1 | 1 |

Feasible range: 160 requests, hotspot:0.8, d 0, fake, OLTP open loop, think 1 s

| passing: rate /s | 1500 threads |
|---|---|
| 1.33333 | plain |
| 1.66667 | none |
| 2 | none |

| plain: rate /s | 1500 threads |
|---|---|
| 1.33333 | pass, 81945.1 tpm |
| 1.66667 | FAIL, 100% completed, backlog +0.1023/s |
| 2 | FAIL, 100% completed, backlog +0.1771/s |

| long-ssi: rate /s | 1500 threads |
|---|---|
| 1.33333 | FAIL, 12% completed, backlog +1.1824/s |
| 1.66667 | FAIL, 17% completed, backlog +1.3149/s |
| 2 | FAIL, 18% completed, backlog +1.7141/s |

| dory-c2: rate /s | 1500 threads |
|---|---|
| 1.33333 | FAIL, 100% completed, backlog +0.0692/s |
| 1.66667 | FAIL, 100% completed, backlog +0.1414/s |
| 2 | FAIL, 100% completed, backlog +0.2462/s |

| method | rate /s | passing / points | most OLTP done tpm, passing | at threads |
|---|---|---|---|---|
| plain | 1.33333 | 1 / 1 | 81945.1 | 1500 |
| plain | 1.66667 | 0 / 1 | no feasible point |  |
| plain | 2 | 0 / 1 | no feasible point |  |
| long-ssi | 1.33333 | 0 / 1 | no feasible point |  |
| long-ssi | 1.66667 | 0 / 1 | no feasible point |  |
| long-ssi | 2 | 0 / 1 | no feasible point |  |
| dory-c2 | 1.33333 | 0 / 1 | no feasible point |  |
| dory-c2 | 1.66667 | 0 / 1 | no feasible point |  |
| dory-c2 | 2 | 0 / 1 | no feasible point |  |

| method | OLTP threads | passing / points | largest passing rate /s |
|---|---|---|---|
| plain | 1500 | 1 / 3 | 1.33333 |
| long-ssi | 1500 | 0 / 3 | no feasible point |
| dory-c2 | 1500 | 0 / 3 | no feasible point |

Invalid runs:

- long-ssi w24-h0.8-d0-a1-t1500-k1-fake-s0-20261228T135622Z: 23 failed
- long-ssi w24-h0.8-d0-a1-t1000-k1-fake-s0-20261228T152325Z: 25 failed
- long-ssi w24-h0.8-d0-a1-t2000-k1-fake-s0-20261228T155411Z: 27 failed
- long-ssi w24-h0.8-d0-a1-t2500-k1-fake-s0-20261228T162711Z: 30 failed
- long-ssi w24-h0.8-d0-a1-t3000-k1-fake-s0-20261228T170121Z: 20 failed
- long-ssi w16-h0.8-d0-a0.666667-t1500-k1-fake-s0-20261228T180849Z: 10 failed
- long-ssi w32-h0.8-d0-a1.33333-t1500-k1-fake-s0-20261228T184400Z: 43 failed
- long-ssi w32-h0.8-d0-a1.66667-t1500-k1-fake-s0-20261228T191817Z: 47 failed
- long-ssi w32-h0.8-d0-a2-t1500-k1-fake-s0-20261228T195037Z: 61 failed

The requests are open loop, sent at a fixed rate. requests: the requests of a run, which arrive rate /s a second, one every 1 / rate seconds, and start at their arrival, whatever else is running, as long as fewer than 256 are in flight; in flight max: the most that ran at once; waited: requests that waited for a turn (inside their latency). OLTP threads: the OLTP transactions beside them (0: none). booked, not booked (rejected, agent errors, failed, timed out) and timed out count requests; a timed-out request does not make a run invalid. completed: of the requests that arrived 0 s after the first or later, the share that ended booked or rejected. backlog /s: how fast the requests that had arrived and not ended grew from then to the last arrival (the slope of a line through samples 5 s apart). pass: completed at least 99% and the backlog grew by at most 5% of the arrival rate, unless the run was judged with other limits; FAIL otherwise. batch s: the release to the last request's end, the arrivals' time included. latency: every request, from its arrival to its end, retries and waits included; a timed-out one ran for its deadline, which counts from the arrival. reasoning / req: reasoning executions (a call Dory reused is not one). db steps / req: tool executions. 40001s: serialization failures. consistent: the share of booked requests whose search saw the inventory and the price their booking changed.

OLTP, open loop: streams that send in turn, each one transaction every think seconds, so one arrives every think / streams seconds, whether the one before it has ended or not. offered tpm: transactions that arrived per minute; done tpm: those that ran, per minute; unfinished: those still queued behind their row's transaction when the last request ended (not executed). latency: every arrival, from its planned arrival to its end, the queue, lock waits and retries included; an unfinished one counts with the time it had waited. queue: the time from arrival to the transaction's begin; queue max: the most transactions of one row in the system when another arrived. lag max ms: the latest a transaction was handed to its row after its planned arrival (inside its latency).

failed: OLTP transactions still failing after their retries; skipped: holds that found no two seats; stale fare: requests plain's booking rejected because the price changed after its search. E: the committed OLTP writes a second on a request's row times the time a request takes without conflicts (4 d), so how many times its row changes while it runs; avg over the requests, max the hottest row's. hot λd: committed OLTP writes per second on the hottest row times d.

Feasible range: a grid has a row per arrival rate and a column per OLTP thread count. The first names the methods that passed at each point (all, none, or their names); a method's own says whether the point passed, with the OLTP transactions done a minute, or what failed. Below it, at each rate the most OLTP transactions done a minute among the passing points, and at each thread count the largest passing rate. no feasible point: no tested point passed, which is not a throughput of 0.
