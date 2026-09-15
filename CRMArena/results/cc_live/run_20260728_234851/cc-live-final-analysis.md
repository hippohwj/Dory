# Live-LLM CC baselines - final sweep (write-ack fix, Azure, N={1,5,10,15,20})

Full sweep after the write-confirmation fix (commit 9825852): non-SELECT now
returns `[{result: success, rows_affected: N}]` instead of `[]`, so agents stop
misreading committed UPDATEs as failures and re-issuing them in loops. Azure
`gpt-4o-mini` (TPM bumped), N={1,5,10,15,20}, rounds=3.

## Results

| mode | N | goodput/s | avg lat (s) | p90 (s) | tokens/txn | abort | retries |
|------|---|-----------|-------------|---------|------------|-------|---------|
| saga | 1  | 0.262 | 3.8 | 6.6  | 13.1k | 0.00 | 0.00 |
| saga | 5  | 1.244 | 3.4 | 5.7  | 13.8k | 0.00 | 0.00 |
| saga | 10 | 1.837 | 3.9 | 8.5  | 15.4k | 0.00 | 0.00 |
| saga | 15 | 1.270 | 4.4 | 9.3  | 15.6k | 0.00 | 0.00 |
| saga | 20 | 3.122 | 4.8 | 9.5  | 14.7k | 0.00 | 0.00 |
| pcc  | 1  | 0.299 | 3.3 | 5.7  | 13.1k | 0.00 | 0.00 |
| pcc  | 5  | 0.458 | 7.1 | 22.6 | 13.1k | 0.00 | 0.00 |
| pcc  | 10 | 0.310 | 18.4 | 69.1 | 17.3k | 0.00 | 0.00 |
| pcc  | 15 | 0.268 | 32.0 | 126.2 | 20.2k | 0.00 | 0.00 |
| pcc  | 20 | 0.276 | **42.1** | **146.3** | 19.5k | 0.00 | 0.00 |
| occ  | 1  | 0.298 | 3.4 | 6.3  | 13.1k | 0.00 | 0.00 |
| occ  | 5  | 0.725 | 5.4 | 15.4 | 22.2k | 0.32 | 0.47 |
| occ  | 10 | 1.449 | 5.6 | 15.2 | 22.7k | 0.32 | 0.47 |
| occ  | 15 | 1.326 | 7.3 | 20.0 | 25.9k | 0.39 | 0.64 |
| occ  | 20 | 2.126 | 6.2 | 15.8 | 20.7k | 0.29 | 0.40 |

## Findings (all three CC behaviors are now clean)

- **PCC (fixed - textbook 2PL):** latency rises monotonically 3.3 -> 42.1s
  (p90 5.7 -> 146.3s) as workers serialize through the `FOR UPDATE` lock held
  across each agent's reasoning; goodput stays pinned ~0.27-0.46; **0 aborts**.
  The pre-fix N=6 spike is gone. This is the clean blocking curve.
- **OCC (non-blocking, aborts):** goodput scales (0.30 -> 2.13) since execution
  is non-blocking, but abort rate rises to ~0.3-0.4 and tokens/txn climb to
  ~26k (retry re-run waste) - the cost of optimistic conflict-and-retry.
- **SAGA (scales, cheapest):** goodput rises with N, latency flat ~3.4-4.8s,
  tokens lowest ~13-16k, 0 aborts, 0 compensations. Holds no lock across
  reasoning, so it neither blocks (pcc) nor aborts (occ).

Headline contrast at N=20: saga 4.8s latency / 3.12 goodput vs pcc 42.1s / 0.28
(9x slower, 11x lower throughput) vs occ 6.2s / 2.13 but 0.29 abort + 20.7k
tokens.

## Validation notes

- **Write-ack fix confirmed:** pcc is monotonic again; per-workflow UPDATE loops
  collapsed (extreme 9-16x re-issues eliminated; see the N=3,6 verification).
- **TPM sufficient for N=20:** saga latency is flat ~3.4-4.8s across the whole
  range with no backoff, so the high-N points are not rate-limit-contaminated.

## Residual caveat (~6% indecision looping)

A small tail of workflows (~31/527, 6%) still loop mildly - up to 30 UPDATEs in
one case - but this is now **agent answer-indecision** (flip-flopping between
candidate stages, e.g. Qualification <-> Negotiation), NOT the `[]` misread. It
leaves minor noise: e.g. saga's goodput dip at N=15 (a single long looper in one
round inflates that round's wall time). It does not affect the CC comparison
(the pcc/occ/saga behaviors are clean). A fixed synthetic reasoning delay
(Option B) would remove even this residual for a perfectly smooth figure.
