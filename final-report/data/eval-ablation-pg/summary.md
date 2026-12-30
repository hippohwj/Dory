The lines at each a:

| condition | a | line | seeds | tasks | mean s | min run | max run | P95 s | LLM calls | booked | rejected | timed out | deviations | early repairs | repairs | 40001s | db steps outside V | window s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-o4 | 2 | ssi | 0,1,2 | 96 | 115.1 | 98.69 | 124.08 | 284.79 | 49.69 | 93 | 0 | 3 | 0 | 0 | 0 |  | 0 |  |
| w16-h0.9-d0-o4 | 2 | base | 0,1,2 | 96 | 25.43 | 25.22 | 25.76 | 29.13 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 5.24 |
| w16-h0.9-d0-o4 | 2 | repair | 0,1,2 | 96 | 25.51 | 25.3 | 25.84 | 29.21 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 5.25 |
| w16-h0.9-d0-o4 | 2 | pushdown | 0,1,2 | 96 | 25.44 | 25.24 | 25.78 | 29.14 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 5.24 |
| w16-h0.9-d0-o4 | 2 | early | 0,1,2 | 96 | 25.53 | 25.32 | 25.86 | 29.23 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 5.26 |
| w16-h0.9-d0-o4 | 4 | ssi | 0,1,2 | 96 | 115.1 | 98.69 | 124.08 | 284.83 | 49.69 | 93 | 0 | 3 | 0 | 0 | 0 |  | 0 |  |
| w16-h0.9-d0-o4 | 4 | base | 0,1,2 | 96 | 25.43 | 25.22 | 25.76 | 29.16 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 9.7 |
| w16-h0.9-d0-o4 | 4 | repair | 0,1,2 | 96 | 25.51 | 25.3 | 25.85 | 29.22 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 9.74 |
| w16-h0.9-d0-o4 | 4 | pushdown | 0,1,2 | 96 | 25.45 | 25.24 | 25.78 | 29.15 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 9.71 |
| w16-h0.9-d0-o4 | 4 | early | 0,1,2 | 96 | 25.53 | 25.32 | 25.87 | 29.25 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 9.75 |
| w16-h0.9-d0-o4 | 6 | ssi | 0,1,2 | 96 | 115.1 | 98.69 | 124.09 | 284.81 | 49.69 | 93 | 0 | 3 | 0 | 0 | 0 |  | 0 |  |
| w16-h0.9-d0-o4 | 6 | base | 0,1,2 | 96 | 37.95 | 33.58 | 45.31 | 76.93 | 16.19 | 96 | 0 | 0 | 0.86 | 0 | 0.86 | 0 | 14.32 | 26.75 |
| w16-h0.9-d0-o4 | 6 | repair | 0,1,2 | 96 | 26.99 | 26.13 | 27.94 | 31.87 | 11.67 | 96 | 0 | 0 | 0.01 | 0.34 | 0.35 | 0 | 10.66 | 14.33 |
| w16-h0.9-d0-o4 | 6 | pushdown | 0,1,2 | 96 | 25.45 | 25.24 | 25.78 | 29.15 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 14.24 |
| w16-h0.9-d0-o4 | 6 | early | 0,1,2 | 96 | 25.53 | 25.32 | 25.87 | 29.23 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 14.31 |
| w16-h0.9-d0-o4 | 8 | ssi | 0,1,2 | 96 | 115.1 | 98.7 | 124.08 | 284.82 | 49.69 | 93 | 0 | 3 | 0 | 0 | 0 |  | 0 |  |
| w16-h0.9-d0-o4 | 8 | base | 0,1,2 | 96 | 79.59 | 73.95 | 83.2 | 193.17 | 34 | 96 | 0 | 0 | 2.88 | 0 | 2.88 | 0 | 30.12 | 72.71 |
| w16-h0.9-d0-o4 | 8 | repair | 0,1,2 | 96 | 44.92 | 41.12 | 47.48 | 93.57 | 19.34 | 96 | 0 | 0 | 0.43 | 1.03 | 1.46 | 0 | 17.92 | 23.09 |
| w16-h0.9-d0-o4 | 8 | pushdown | 0,1,2 | 96 | 25.45 | 25.24 | 25.78 | 29.15 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 18.56 |
| w16-h0.9-d0-o4 | 8 | early | 0,1,2 | 96 | 25.53 | 25.32 | 25.86 | 29.24 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 18.64 |

The steps of the stack (mean latency in s, over the seeds both lines ran; difference: second - first):

| condition | a | step | seeds | first | second | difference | sd | min | max |
|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-o4 | 2 | ssi -> base | 0,1,2 | 115.1 | 25.43 | -89.67 | 14.12 | -98.32 | -73.38 |
| w16-h0.9-d0-o4 | 2 | base -> repair | 0,1,2 | 25.43 | 25.51 | 0.08 | 0.01 | 0.07 | 0.08 |
| w16-h0.9-d0-o4 | 2 | base -> pushdown | 0,1,2 | 25.43 | 25.45 | 0.02 | 0.01 | 0.01 | 0.02 |
| w16-h0.9-d0-o4 | 2 | pushdown -> early | 0,1,2 | 25.45 | 25.53 | 0.08 | 0.01 | 0.08 | 0.09 |
| w16-h0.9-d0-o4 | 4 | ssi -> base | 0,1,2 | 115.1 | 25.43 | -89.67 | 14.12 | -98.32 | -73.38 |
| w16-h0.9-d0-o4 | 4 | base -> repair | 0,1,2 | 25.43 | 25.51 | 0.08 | 0.01 | 0.08 | 0.09 |
| w16-h0.9-d0-o4 | 4 | base -> pushdown | 0,1,2 | 25.43 | 25.45 | 0.02 | 0.01 | 0.01 | 0.02 |
| w16-h0.9-d0-o4 | 4 | pushdown -> early | 0,1,2 | 25.45 | 25.53 | 0.08 | 0.01 | 0.08 | 0.09 |
| w16-h0.9-d0-o4 | 6 | ssi -> base | 0,1,2 | 115.1 | 37.95 | -77.16 | 12.68 | -88.95 | -63.74 |
| w16-h0.9-d0-o4 | 6 | base -> repair | 0,1,2 | 37.95 | 26.99 | -10.95 | 5.56 | -17.37 | -7.45 |
| w16-h0.9-d0-o4 | 6 | base -> pushdown | 0,1,2 | 37.95 | 25.45 | -12.5 | 6.12 | -19.53 | -8.34 |
| w16-h0.9-d0-o4 | 6 | pushdown -> early | 0,1,2 | 25.45 | 25.53 | 0.08 | 0.01 | 0.08 | 0.09 |
| w16-h0.9-d0-o4 | 8 | ssi -> base | 0,1,2 | 115.1 | 79.59 | -35.51 | 9.45 | -42.45 | -24.75 |
| w16-h0.9-d0-o4 | 8 | base -> repair | 0,1,2 | 79.59 | 44.92 | -34.67 | 1.6 | -35.72 | -32.83 |
| w16-h0.9-d0-o4 | 8 | base -> pushdown | 0,1,2 | 79.59 | 25.45 | -54.14 | 4.9 | -57.96 | -48.62 |
| w16-h0.9-d0-o4 | 8 | pushdown -> early | 0,1,2 | 25.45 | 25.53 | 0.08 | 0.0 | 0.08 | 0.08 |

Every run made:

| run | used | mean s | P95 s | LLM calls | timed out | hot fare changes / s | slowest commit s | stalled | problems |
|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-o4-a2-ssi-fake-s0-20261230T142639Z | yes | 124.08 | 286.19 | 53.5 | 1 |  | 0.024198 | no |  |
| w16-h0.9-d0-o4-a2-ssi-fake-s1-20261230T143455Z | yes | 122.53 | 261.67 | 53 | 1 |  | 0.006513 | no |  |
| w16-h0.9-d0-o4-a2-ssi-fake-s2-20261230T144316Z | yes | 98.69 | 236.71 | 42.56 | 1 |  | 0.013885 | no |  |
| w16-h0.9-d0-o4-a2-base-fake-s0-20261230T140734Z | yes | 25.76 | 29.26 | 11 | 0 |  | 0.00556 | no |  |
| w16-h0.9-d0-o4-a2-base-fake-s1-20261230T141742Z | yes | 25.22 | 27.76 | 11 | 0 |  | 0.005056 | no |  |
| w16-h0.9-d0-o4-a2-base-fake-s2-20261230T141824Z | yes | 25.31 | 29.4 | 11 | 0 |  | 0.00539 | no |  |
| w16-h0.9-d0-o4-a2-repair-fake-s0-20261230T140738Z | yes | 25.84 | 29.34 | 11 | 0 |  | 0.006126 | no |  |
| w16-h0.9-d0-o4-a2-repair-fake-s1-20261230T141746Z | yes | 25.3 | 27.84 | 11 | 0 |  | 0.00512 | no |  |
| w16-h0.9-d0-o4-a2-repair-fake-s2-20261230T141828Z | yes | 25.38 | 29.48 | 11 | 0 |  | 0.007955 | no |  |
| w16-h0.9-d0-o4-a2-pushdown-fake-s0-20261230T142643Z | yes | 25.78 | 29.27 | 11 | 0 |  | 0.004387 | no |  |
| w16-h0.9-d0-o4-a2-pushdown-fake-s1-20261230T143503Z | yes | 25.24 | 27.79 | 11 | 0 |  | 0.004966 | no |  |
| w16-h0.9-d0-o4-a2-pushdown-fake-s2-20261230T144328Z | yes | 25.32 | 29.39 | 11 | 0 |  | 0.002973 | no |  |
| w16-h0.9-d0-o4-a2-early-fake-s0-20261230T142652Z | yes | 25.86 | 29.36 | 11 | 0 |  | 0.008592 | no |  |
| w16-h0.9-d0-o4-a2-early-fake-s1-20261230T143512Z | yes | 25.32 | 27.87 | 11 | 0 |  | 0.007474 | no |  |
| w16-h0.9-d0-o4-a2-early-fake-s2-20261230T144337Z | yes | 25.41 | 29.47 | 11 | 0 |  | 0.004196 | no |  |
| w16-h0.9-d0-o4-a4-ssi-fake-s0-20261230T142627Z | yes | 124.08 | 286.23 | 53.5 | 1 |  | 0.025216 | no |  |
| w16-h0.9-d0-o4-a4-ssi-fake-s1-20261230T143425Z | yes | 122.53 | 261.69 | 53 | 1 |  | 0.006647 | no |  |
| w16-h0.9-d0-o4-a4-ssi-fake-s2-20261230T143925Z | yes | 98.69 | 236.7 | 42.56 | 1 |  | 0.026473 | no |  |
| w16-h0.9-d0-o4-a4-base-fake-s0-20261230T140726Z | yes | 25.76 | 29.27 | 11 | 0 |  | 0.00758 | no |  |
| w16-h0.9-d0-o4-a4-base-fake-s1-20261230T141001Z | yes | 25.22 | 27.76 | 11 | 0 |  | 0.014461 | no |  |
| w16-h0.9-d0-o4-a4-base-fake-s2-20261230T141807Z | yes | 25.31 | 29.38 | 11 | 0 |  | 0.004014 | no |  |
| w16-h0.9-d0-o4-a4-repair-fake-s0-20261230T140730Z | yes | 25.85 | 29.35 | 11 | 0 |  | 0.006026 | no |  |
| w16-h0.9-d0-o4-a4-repair-fake-s1-20261230T141005Z | yes | 25.3 | 27.83 | 11 | 0 |  | 0.00196 | no |  |
| w16-h0.9-d0-o4-a4-repair-fake-s2-20261230T141811Z | yes | 25.39 | 29.47 | 11 | 0 |  | 0.003989 | no |  |
| w16-h0.9-d0-o4-a4-pushdown-fake-s0-20261230T142631Z | yes | 25.78 | 29.28 | 11 | 0 |  | 0.014713 | no |  |
| w16-h0.9-d0-o4-a4-pushdown-fake-s1-20261230T143431Z | yes | 25.24 | 27.79 | 11 | 0 |  | 0.012272 | no |  |
| w16-h0.9-d0-o4-a4-pushdown-fake-s2-20261230T144031Z | yes | 25.32 | 29.39 | 11 | 0 |  | 0.002572 | no |  |
| w16-h0.9-d0-o4-a4-early-fake-s0-20261230T142635Z | yes | 25.87 | 29.37 | 11 | 0 |  | 0.011942 | no |  |
| w16-h0.9-d0-o4-a4-early-fake-s1-20261230T143451Z | yes | 25.32 | 27.87 | 11 | 0 |  | 0.009662 | no |  |
| w16-h0.9-d0-o4-a4-early-fake-s2-20261230T144256Z | yes | 25.4 | 29.47 | 11 | 0 |  | 0.004168 | no |  |
| w16-h0.9-d0-o4-a6-ssi-fake-s0-20261230T142004Z | yes | 124.09 | 286.22 | 53.5 | 1 |  | 0.008156 | no |  |
| w16-h0.9-d0-o4-a6-ssi-fake-s1-20261230T142733Z | yes | 122.53 | 261.76 | 53 | 1 |  | 0.012479 | no |  |
| w16-h0.9-d0-o4-a6-ssi-fake-s2-20261230T143844Z | yes | 98.69 | 236.69 | 42.56 | 1 |  | 0.02575 | no |  |
| w16-h0.9-d0-o4-a6-base-fake-s0-20261230T140718Z | yes | 45.31 | 87.94 | 19.06 | 0 |  | 0.004508 | no |  |
| w16-h0.9-d0-o4-a6-base-fake-s1-20261230T140953Z | yes | 33.58 | 58.01 | 14.56 | 0 |  | 0.007022 | no |  |
| w16-h0.9-d0-o4-a6-base-fake-s2-20261230T141759Z | yes | 34.95 | 56.95 | 14.94 | 0 |  | 0.237262 | no |  |
| w16-h0.9-d0-o4-a6-repair-fake-s0-20261230T140722Z | yes | 27.94 | 33.44 | 12 | 0 |  | 0.006277 | no |  |
| w16-h0.9-d0-o4-a6-repair-fake-s1-20261230T140957Z | yes | 26.13 | 29.36 | 11.38 | 0 |  | 0.006005 | no |  |
| w16-h0.9-d0-o4-a6-repair-fake-s2-20261230T141803Z | yes | 26.91 | 30.99 | 11.62 | 0 |  | 0.013494 | no |  |
| w16-h0.9-d0-o4-a6-pushdown-fake-s0-20261230T142605Z | yes | 25.78 | 29.28 | 11 | 0 |  | 0.012594 | no |  |
| w16-h0.9-d0-o4-a6-pushdown-fake-s1-20261230T143036Z | yes | 25.24 | 27.79 | 11 | 0 |  | 0.011343 | no |  |
| w16-h0.9-d0-o4-a6-pushdown-fake-s2-20261230T143851Z | yes | 25.32 | 29.39 | 11 | 0 |  | 0.014112 | no |  |
| w16-h0.9-d0-o4-a6-early-fake-s0-20261230T142611Z | yes | 25.87 | 29.37 | 11 | 0 |  | 0.006462 | no |  |
| w16-h0.9-d0-o4-a6-early-fake-s1-20261230T143208Z | yes | 25.32 | 27.85 | 11 | 0 |  | 0.007818 | no |  |
| w16-h0.9-d0-o4-a6-early-fake-s2-20261230T143859Z | yes | 25.4 | 29.48 | 11 | 0 |  | 0.002963 | no |  |
| w16-h0.9-d0-o4-a8-ssi-fake-s0-20261230T141832Z | yes | 124.08 | 286.22 | 53.5 | 1 |  | 0.012647 | no |  |
| w16-h0.9-d0-o4-a8-ssi-fake-s1-20261230T142656Z | yes | 122.53 | 261.79 | 53 | 1 |  | 0.0165 | no |  |
| w16-h0.9-d0-o4-a8-ssi-fake-s2-20261230T143524Z | yes | 98.7 | 236.77 | 42.56 | 1 |  | 0.024699 | no |  |
| w16-h0.9-d0-o4-a8-base-fake-s0-20261230T140710Z | yes | 81.63 | 178.06 | 35 | 0 |  | 0.028663 | no |  |
| w16-h0.9-d0-o4-a8-base-fake-s1-20261230T140945Z | yes | 83.2 | 174.07 | 35.5 | 0 |  | 0.018025 | no |  |
| w16-h0.9-d0-o4-a8-base-fake-s2-20261230T141751Z | yes | 73.95 | 179.21 | 31.5 | 0 |  | 0.016759 | no |  |
| w16-h0.9-d0-o4-a8-repair-fake-s0-20261230T140714Z | yes | 46.17 | 104.19 | 19.78 | 0 |  | 0.016641 | no |  |
| w16-h0.9-d0-o4-a8-repair-fake-s1-20261230T140949Z | yes | 47.48 | 91.04 | 20.41 | 0 |  | 0.007039 | no |  |
| w16-h0.9-d0-o4-a8-repair-fake-s2-20261230T141755Z | yes | 41.12 | 90.29 | 17.84 | 0 |  | 0.016571 | no |  |
| w16-h0.9-d0-o4-a8-pushdown-fake-s0-20261230T141838Z | yes | 25.78 | 29.27 | 11 | 0 |  | 0.017416 | no |  |
| w16-h0.9-d0-o4-a8-pushdown-fake-s1-20261230T142700Z | yes | 25.24 | 27.78 | 11 | 0 |  | 0.005822 | no |  |
| w16-h0.9-d0-o4-a8-pushdown-fake-s2-20261230T143551Z | yes | 25.33 | 29.39 | 11 | 0 |  | 0.00664 | no |  |
| w16-h0.9-d0-o4-a8-early-fake-s0-20261230T141906Z | yes | 25.86 | 29.35 | 11 | 0 |  | 0.003773 | no |  |
| w16-h0.9-d0-o4-a8-early-fake-s1-20261230T142726Z | yes | 25.32 | 27.87 | 11 | 0 |  | 0.003303 | no |  |
| w16-h0.9-d0-o4-a8-early-fake-s2-20261230T143831Z | yes | 25.41 | 29.49 | 11 | 0 |  | 0.010533 | no |  |

No real model was called. The calls replayed would have cost about $287 at the calibration's model's list price.

a: the model calls after the search. Lines: ssi (Long-SSI, with base's tools), base (Dory's protocol), repair (base and early repair), reduction (base and observation reduction), full (both, the whole of Dory). Beside them, when run: pushdown (base and predicate pushdown), early (pushdown and early repair), prefix (base with prefix repair). Every model call is an LLM replay: a scripted answer held to a latency drawn from real gpt-4o calls of its class. Latency is a task's, from its start to its end, a timed-out task with the time it took; mean is over the runs' means, min run and max run the lowest and the highest of them, P95 over all tasks. LLM calls: calls made a task, the profile's included (11 without a repeat). Deviations, repairs, 40001s (V's), db steps outside V: Dory's events a task. Window: from the search's last read before the commit to the commit. A stalled run had a probe commit slower than 0.5 s.
