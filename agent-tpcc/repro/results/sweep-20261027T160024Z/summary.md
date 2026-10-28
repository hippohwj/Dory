# TPC-C agent on Dory: contention at rising concurrency

Started 2026-10-27 16:00:24 UTC, commit 962e895 with uncommitted changes; seeds [0, 1, 2]; 10 s per model call, 10 s per reasoning stage; the rest as contention.py. Each cell is the mean over the seeds.

| Background | Task type | Passed | E2E mean (s) | E2E max (s) | Type goodput (tasks/s) | Whole goodput (tasks/s) | Deviations/task | Conflicts/task | Aborted V time/task (s) | Model calls/task |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Agent | 3/3 | 52.0 | 52.0 | 0.019 | 0.019 | 0.00 | 0.00 | 0.00 | 5.00 |
| 4 | Agent | 3/3 | 52.0 | 52.0 | 0.019 | 0.019 | 0.00 | 0.00 | 0.00 | 5.00 |
| 4 | NewOrder on (W1, D1) | 3/3 | 21.7 | 22.2 | 0.090 | 0.038 | 0.50 | 0.50 | 0.28 | 2.00 |
| 4 | Stock in W2/W3 | 3/3 | 21.2 | 21.3 | 0.094 | 0.038 | 0.00 | 0.17 | 0.06 | 2.00 |
| 8 | Agent | 3/3 | 52.1 | 52.1 | 0.019 | 0.019 | 0.00 | 0.00 | 0.00 | 5.00 |
| 8 | NewOrder on (W1, D1) | 3/3 | 23.5 | 25.4 | 0.157 | 0.077 | 1.50 | 1.50 | 1.16 | 2.00 |
| 8 | Stock in W2/W3 | 3/3 | 21.7 | 22.3 | 0.179 | 0.077 | 0.50 | 0.58 | 0.30 | 2.00 |
| 16 | Agent | 3/3 | 52.0 | 52.0 | 0.019 | 0.019 | 0.00 | 0.00 | 0.00 | 5.00 |
| 16 | NewOrder on (W1, D1) | 3/3 | 29.6 | 35.9 | 0.223 | 0.154 | 3.29 | 3.33 | 3.95 | 2.00 |
| 16 | Stock in W2/W3 | 3/3 | 23.3 | 25.2 | 0.318 | 0.154 | 1.50 | 1.50 | 1.10 | 2.00 |
| 32 | Agent | 3/3 | 69.1 | 69.1 | 0.015 | 0.014 | 1.67 | 0.33 | 0.71 | 6.33 |
| 32 | NewOrder on (W1, D1) | 3/3 | 46.7 | 68.5 | 0.234 | 0.217 | 6.08 | 6.67 | 11.60 | 2.00 |
| 32 | Stock in W2/W3 | 3/3 | 29.8 | 36.8 | 0.435 | 0.217 | 3.42 | 3.52 | 4.08 | 2.00 |
| 64 | Agent | 3/3 | 98.4 | 98.4 | 0.010 | 0.007 | 3.67 | 0.33 | 2.49 | 8.67 |
| 64 | NewOrder on (W1, D1) | 3/3 | 85.5 | 150.7 | 0.212 | 0.212 | 11.28 | 15.94 | 24.93 | 2.00 |
| 64 | Stock in W2/W3 | 3/3 | 49.2 | 73.5 | 0.437 | 0.212 | 5.72 | 10.15 | 12.06 | 2.00 |
