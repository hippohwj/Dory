# Live-LLM CC baselines - authoritative all-fixes run, N={1,3,6,9,12}

Definitive live-agent run: `--reset-first` (pristine 1170-row fixture) with every
connector-level fix active - `[]` write-confirmation, destructive-DML block,
fail-fast opp-existence check, matched-rows ack (CLIENT_FOUND_ROWS), and
value-in-ack. Azure `gpt-4o-mini`, rounds=3, all 3 rounds genuinely contend.

## Results

| mode | N | goodput/s | avg lat (s) | p90 (s) | tokens/txn | abort | retries |
|------|---|-----------|-------------|---------|------------|-------|---------|
| saga | 1 | 0.142 | 7.0 | 8.7 | 20.7k | 0.00 | 0.00 |
| saga | 3 | 0.334 | 7.6 | 10.9 | 25.0k | 0.00 | 0.00 |
| saga | 6 | 0.591 | 7.4 | 10.1 | 23.1k | 0.00 | 0.00 |
| saga | 9 | 0.871 | 7.5 | 9.8 | 25.0k | 0.00 | 0.00 |
| saga | 12 | 1.257 | 6.8 | 9.1 | 22.3k | 0.00 | 0.00 |
| pcc | 1 | 0.133 | 7.5 | 8.5 | 22.3k | 0.00 | 0.00 |
| pcc | 3 | 0.112 | 17.2 | 35.7 | 29.8k | 0.10 | 0.11 |
| pcc | 6 | 0.071 | 49.9 | 95.3 | 48.0k | 0.14 | 0.17 |
| pcc | 9 | 0.090 | 54.8 | 103.6 | 36.3k | 0.04 | 0.04 |
| pcc | 12 | 0.075 | **84.4** | 155.1 | 45.1k | 0.03 | 0.03 |
| occ | 1 | 0.174 | 5.7 | 6.3 | 19.2k | 0.00 | 0.00 |
| occ | 3 | 0.187 | 10.9 | 18.6 | 35.5k | 0.40 | 0.67 |
| occ | 6 | 0.327 | 13.3 | 26.2 | 44.4k | 0.53 | 1.11 |
| occ | 9 | 0.402 | 11.7 | 24.0 | 38.6k | 0.49 | 0.96 |
| occ | 12 | 0.576 | 11.2 | 19.0 | 36.3k | 0.45 | 0.83 |

## Findings

- **SAGA**: scales (goodput 0.14 -> 1.26), flat ~7s latency, cheapest ~22-25k
  tokens, 0 aborts / 0 compensations. Holds no lock across reasoning.
- **PCC**: blocks - latency rises monotonically 7.5 -> 84.4s (p90 155s), goodput
  pinned ~0.07-0.13. Pays in the clock (and, from serialization drift + residual
  agent indecision, in tokens ~45-48k), with near-0 aborts.
- **OCC**: non-blocking - goodput scales to 0.58; abort rate rises to a plateau
  ~0.4-0.5 and tokens climb to ~40-44k (retry re-run waste); latency stays
  bounded ~11-13s (parallel re-execution).

Headline trade-off: **saga pays neither; PCC pays in latency (blocking); OCC
pays in tokens+aborts (retries).** OCC still beats PCC on latency/goodput at
every N (no crossover) - the live-LLM timing jitter keeps OCC's retries parallel
and bounded.

## Fixes verified

- All 455 UPDATE acks report `rows_affected: 1` (no `rows_affected: 0`): the
  drift-induced "did my update work?" loop is eliminated.
- Data-integrity guards in place: no agent DELETE possible; fixture verified
  pristine before the run.

## Residual (not connector-fixable)

~18% of workflow-runs (66/367) still loop, now purely from **agent
answer-indecision** - gpt-4o-mini flip-flops between candidate stages
(Qualification <-> Negotiation) because its determination logic is unstable.
This is amplified under PCC (serialized workers read a drifted state at their
first read, prompting repeated re-determination) and keeps PCC's token bill
elevated. It is a live-model limitation, not an artifact; removing it requires
the fixed-delay control (Option B), which would also surface the OCC/PCC
crossover.
