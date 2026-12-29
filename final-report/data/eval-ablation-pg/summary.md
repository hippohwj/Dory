The lines at each a:

| condition | a | line | seeds | tasks | mean s | min run | max run | P95 s | LLM calls | booked | rejected | timed out | deviations | early repairs | repairs | 40001s | db steps outside V | window s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-r1-k45-pf | 2 | base | 0,1,2 | 96 | 71.49 | 64.79 | 79.15 | 164.5 | 27.43 | 96 | 0 | 0 | 8.22 | 0 | 8.22 | 0.03 | 18.21 | 51.19 |
| w16-h0.9-d0-r1-k45-pf | 2 | reduction | 0,1,2 | 96 | 25.64 | 25.41 | 25.95 | 29.25 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 5.29 |
| w16-h0.9-d0-r1-k45-pf | 2 | full | 0,1,2 | 96 | 25.83 | 25.65 | 26.11 | 29.42 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 5.34 |
| w16-h0.9-d0-r1-k45-pf | 4 | base | 0,1,2 | 96 | 135.64 | 122.13 | 144.99 | 300.08 | 54.94 | 85 | 0 | 11 | 11.11 | 0 | 11.11 | 0.02 | 42.86 | 98.48 |
| w16-h0.9-d0-r1-k45-pf | 4 | reduction | 0,1,2 | 96 | 25.63 | 25.39 | 25.95 | 29.22 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 9.77 |
| w16-h0.9-d0-r1-k45-pf | 4 | full | 0,1,2 | 96 | 25.85 | 25.62 | 26.18 | 29.64 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 9.9 |
| w16-h0.9-d0-r1-k45-pf | 6 | base | 0,1,2 | 96 | 185.39 | 175.78 | 198.4 | 300.14 | 77.98 | 62 | 0 | 34 | 11.45 | 0 | 11.45 | 0.01 | 65.62 | 111.4 |
| w16-h0.9-d0-r1-k45-pf | 6 | reduction | 0,1,2 | 96 | 25.64 | 25.44 | 25.96 | 29.31 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 14.33 |
| w16-h0.9-d0-r1-k45-pf | 6 | full | 0,1,2 | 96 | 25.83 | 25.61 | 26.19 | 29.52 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 14.47 |
| w16-h0.9-d0-r1-k45-pf | 8 | base | 0,1,2 | 96 | 196.91 | 184.1 | 213.57 | 300.13 | 84.22 | 51 | 0 | 45 | 9.46 | 0 | 9.46 | 0.02 | 73.9 | 98.9 |
| w16-h0.9-d0-r1-k45-pf | 8 | reduction | 0,1,2 | 96 | 25.66 | 25.43 | 25.99 | 29.3 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 18.66 |
| w16-h0.9-d0-r1-k45-pf | 8 | full | 0,1,2 | 96 | 25.82 | 25.6 | 26.14 | 29.57 | 11 | 96 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 18.82 |

The steps of the stack (mean latency in s, over the seeds both lines ran; difference: second - first):

| condition | a | step | seeds | first | second | difference | sd | min | max |
|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-r1-k45-pf | 2 | base -> reduction | 0,1,2 | 71.49 | 25.64 | -45.85 | 7.34 | -53.74 | -39.23 |
| w16-h0.9-d0-r1-k45-pf | 2 | reduction -> full | 0,1,2 | 25.64 | 25.83 | 0.19 | 0.04 | 0.16 | 0.24 |
| w16-h0.9-d0-r1-k45-pf | 2 | base -> full | 0,1,2 | 71.49 | 25.83 | -45.66 | 7.3 | -53.5 | -39.06 |
| w16-h0.9-d0-r1-k45-pf | 4 | base -> reduction | 0,1,2 | 135.64 | 25.63 | -110.02 | 11.98 | -119.6 | -96.59 |
| w16-h0.9-d0-r1-k45-pf | 4 | reduction -> full | 0,1,2 | 25.63 | 25.85 | 0.22 | 0.01 | 0.21 | 0.23 |
| w16-h0.9-d0-r1-k45-pf | 4 | base -> full | 0,1,2 | 135.64 | 25.85 | -109.79 | 11.97 | -119.37 | -96.38 |
| w16-h0.9-d0-r1-k45-pf | 6 | base -> reduction | 0,1,2 | 185.39 | 25.64 | -159.75 | 11.8 | -172.96 | -150.26 |
| w16-h0.9-d0-r1-k45-pf | 6 | reduction -> full | 0,1,2 | 25.64 | 25.83 | 0.19 | 0.03 | 0.17 | 0.23 |
| w16-h0.9-d0-r1-k45-pf | 6 | base -> full | 0,1,2 | 185.39 | 25.83 | -159.56 | 11.81 | -172.79 | -150.09 |
| w16-h0.9-d0-r1-k45-pf | 8 | base -> reduction | 0,1,2 | 196.91 | 25.66 | -171.25 | 15.24 | -188.14 | -158.54 |
| w16-h0.9-d0-r1-k45-pf | 8 | reduction -> full | 0,1,2 | 25.66 | 25.82 | 0.16 | 0.01 | 0.15 | 0.17 |
| w16-h0.9-d0-r1-k45-pf | 8 | base -> full | 0,1,2 | 196.91 | 25.82 | -171.09 | 15.23 | -187.97 | -158.39 |

Every run made:

| run | used | mean s | P95 s | LLM calls | timed out | hot fare changes / s | slowest commit s | stalled | problems |
|---|---|---|---|---|---|---|---|---|---|
| w16-h0.9-d0-r1-k45-pf-a2-base-fake-s0-20261228T175210Z | yes | 70.54 | 169.08 | 26.78 | 0 | 0.0837 | 0.062586 | no |  |
| w16-h0.9-d0-r1-k45-pf-a2-base-fake-s1-20261228T183459Z | yes | 79.15 | 169.46 | 30.56 | 0 | 0.0931 | 0.077812 | no |  |
| w16-h0.9-d0-r1-k45-pf-a2-base-fake-s2-20261228T191459Z | yes | 64.79 | 137.69 | 24.94 | 0 | 0.0791 | 0.060389 | no |  |
| w16-h0.9-d0-r1-k45-pf-a2-reduction-fake-s0-20261228T175628Z | yes | 25.95 | 29.36 | 11 | 0 | 0.1038 | 0.006736 | no |  |
| w16-h0.9-d0-r1-k45-pf-a2-reduction-fake-s1-20261228T183358Z | yes | 25.41 | 27.95 | 11 | 0 | 0.0927 | 0.011961 | no |  |
| w16-h0.9-d0-r1-k45-pf-a2-reduction-fake-s2-20261228T191854Z | yes | 25.56 | 29.54 | 11 | 0 | 0.0523 | 0.019054 | no |  |
| w16-h0.9-d0-r1-k45-pf-a2-full-fake-s0-20261228T175733Z | yes | 26.11 | 29.53 | 11 | 0 | 0.1031 | 0.008774 | no |  |
| w16-h0.9-d0-r1-k45-pf-a2-full-fake-s1-20261228T183257Z | yes | 25.65 | 28.26 | 11 | 0 | 0.0915 | 0.00764 | no |  |
| w16-h0.9-d0-r1-k45-pf-a2-full-fake-s2-20261228T191958Z | yes | 25.73 | 29.67 | 11 | 0 | 0.0519 | 0.004128 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-base-fake-s0-20261228T175838Z | yes | 139.81 | 297.13 | 56.47 | 2 | 0.0731 | 0.051954 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-base-fake-s1-20261228T184104Z | yes | 144.99 | 300.1 | 59.06 | 6 | 0.0846 | 0.051034 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-base-fake-s2-20261228T192103Z | yes | 122.13 | 300.06 | 49.28 | 3 | 0.0834 | 0.053248 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-reduction-fake-s0-20261228T180617Z | yes | 25.95 | 29.34 | 11 | 0 | 0.1037 | 0.004814 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-reduction-fake-s1-20261228T184003Z | yes | 25.39 | 27.94 | 11 | 0 | 0.0929 | 0.006052 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-reduction-fake-s2-20261228T192809Z | yes | 25.54 | 29.47 | 11 | 0 | 0.0524 | 0.006985 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-full-fake-s0-20261228T180722Z | yes | 26.18 | 29.72 | 11 | 0 | 0.1028 | 0.015972 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-full-fake-s1-20261228T183902Z | yes | 25.62 | 28.22 | 11 | 0 | 0.0921 | 0.021184 | no |  |
| w16-h0.9-d0-r1-k45-pf-a4-full-fake-s2-20261228T192913Z | yes | 25.75 | 29.63 | 11 | 0 | 0.0521 | 0.021024 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-base-fake-s0-20261228T180828Z | yes | 181.98 | 300.09 | 77.22 | 8 | 0.0673 | 0.050578 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-base-fake-s1-20261228T185241Z | yes | 198.4 | 300.14 | 83.78 | 16 | 0.0866 | 0.336949 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-base-fake-s2-20261228T193018Z | yes | 175.78 | 300.11 | 72.94 | 10 | 0.09 | 0.056661 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-reduction-fake-s0-20261228T181830Z | yes | 25.96 | 29.38 | 11 | 0 | 0.1039 | 0.008183 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-reduction-fake-s1-20261228T185141Z | yes | 25.44 | 27.97 | 11 | 0 | 0.0928 | 0.010515 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-reduction-fake-s2-20261228T194026Z | yes | 25.52 | 29.44 | 11 | 0 | 0.0525 | 0.012734 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-full-fake-s0-20261228T181934Z | yes | 26.19 | 29.63 | 11 | 0 | 0.103 | 0.008042 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-full-fake-s1-20261228T185039Z | yes | 25.61 | 28.29 | 11 | 0 | 0.0917 | 0.017149 | no |  |
| w16-h0.9-d0-r1-k45-pf-a6-full-fake-s2-20261228T194130Z | yes | 25.69 | 29.61 | 11 | 0 | 0.0522 | 0.003138 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-base-fake-s0-20261228T182039Z | yes | 193.06 | 300.11 | 82.88 | 14 | 0.0666 | 0.050985 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-base-fake-s1-20261228T190451Z | yes | 213.57 | 300.14 | 91.31 | 17 | 0.0866 | 0.038745 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-base-fake-s2-20261228T194234Z | yes | 184.1 | 300.12 | 78.47 | 14 | 0.09 | 0.054535 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-reduction-fake-s0-20261228T183047Z | yes | 25.99 | 29.41 | 11 | 0 | 0.1038 | 0.00587 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-reduction-fake-s1-20261228T190351Z | yes | 25.43 | 27.96 | 11 | 0 | 0.0929 | 0.01022 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-reduction-fake-s2-20261228T195242Z | yes | 25.56 | 29.45 | 11 | 0 | 0.0522 | 0.009609 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-full-fake-s0-20261228T183152Z | yes | 26.14 | 29.67 | 11 | 0 | 0.103 | 0.015884 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-full-fake-s1-20261228T190249Z | yes | 25.6 | 28.24 | 11 | 0 | 0.0918 | 0.003506 | no |  |
| w16-h0.9-d0-r1-k45-pf-a8-full-fake-s2-20261228T195347Z | yes | 25.71 | 29.59 | 11 | 0 | 0.052 | 0.019136 | no |  |

No real model was called. The calls replayed would have cost about $238 at the calibration's model's list price.

a: the model calls after the search. Lines: base, reduction (base and observation reduction), full (early repair too, the whole of Dory). Beside them, when run: pushdown (base and predicate pushdown), early (pushdown and early repair), prefix (base with prefix repair). Every model call is an LLM replay: a scripted answer held to a latency drawn from real gpt-4o calls of its class. Latency is a task's, from its start to its end, a timed-out task with the time it took; mean is over the runs' means, min run and max run the lowest and the highest of them, P95 over all tasks. LLM calls: calls made a task, the profile's included (11 without a repeat). Deviations, repairs, 40001s (V's), db steps outside V: Dory's events a task. Window: from the search's last read before the commit to the commit. A stalled run had a probe commit slower than 0.5 s.
