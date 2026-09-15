# Live-LLM CC baselines - N={1,3,6,9,12} (Azure, write-ack fix)

Companion run to `run_20260728_234851` (N={1,5,10,15,20}), on the same config:
Azure `gpt-4o-mini`, rounds=3, write-ack fix (commit 9825852) in place. Separate
run dir - prior runs untouched. Metrics/goodput computed the default way
(aggregate over the 3 rounds: sum committed / sum per-round walls).

## Results

| mode | N | goodput/s | avg lat (s) | p90 (s) | tokens/txn | abort | retries |
|------|---|-----------|-------------|---------|------------|-------|---------|
| saga | 1  | 0.285 | 3.5 | 6.2  | 13.1k | 0.00 | 0.00 |
| saga | 3  | 0.648 | 3.9 | 9.0  | 14.2k | 0.00 | 0.00 |
| saga | 6  | 1.335 | 3.9 | 8.6  | 14.7k | 0.00 | 0.00 |
| saga | 9  | 1.813 | 3.8 | 7.9  | 14.2k | 0.00 | 0.00 |
| saga | 12 | 1.705 | 4.5 | 9.7  | 16.6k | 0.00 | 0.00 |
| pcc  | 1  | 0.303 | 3.3 | 5.3  | 13.1k | 0.00 | 0.00 |
| pcc  | 3  | 0.248 | 8.5 | 31.5 | 19.2k | 0.00 | 0.00 |
| pcc  | 6  | 0.301 | 11.7 | 49.6 | 17.8k | 0.00 | 0.00 |
| pcc  | 9  | 0.292 | 14.2 | 48.5 | 18.4k | 0.00 | 0.00 |
| pcc  | 12 | 0.280 | **22.5** | 83.7 | 19.5k | 0.00 | 0.00 |
| occ  | 1  | 0.245 | 4.1 | 7.5  | 13.1k | 0.00 | 0.00 |
| occ  | 3  | 0.525 | 4.8 | 12.3 | 18.0k | 0.18 | 0.22 |
| occ  | 6  | 0.675 | 5.5 | 15.1 | 21.7k | 0.31 | 0.44 |
| occ  | 9  | 1.195 | 5.2 | 11.9 | 20.5k | 0.25 | 0.33 |
| occ  | 12 | 1.324 | 5.8 | 13.6 | 22.2k | 0.31 | 0.44 |

## Findings (consistent with the N={1,5,10,15,20} run)

- **PCC - clean monotonic 2PL blocking:** latency rises smoothly 3.3 -> 22.5s
  (p90 to 83.7s), goodput pinned ~0.28-0.30, 0 aborts. No N=6 spike - the
  write-ack fix removed the agent-looping that previously poisoned the lock-hold
  times.
- **OCC - non-blocking, bounded per-workflow cost:** goodput scales (0.25 ->
  1.32), latency flat ~5s, but abort rate plateaus ~0.25-0.31 and tokens/txn
  climb to ~22k (retry re-run waste). Per-workflow retries saturate (~1.5), so
  abort rate and latency plateau rather than climb; only the aggregate token
  bill grows with N.
- **SAGA - scales, cheapest:** goodput rises with N, latency flat ~3.5-4.5s,
  tokens lowest ~13-17k, 0 aborts / 0 compensations.

## Caveat (same as prior runs)

Round-to-round variance is opportunity/agent-behavior driven: the fixed Zipfian
sample lands round 1 on a "full-work" opp (real contention) and rounds 2-3 on a
"bail" opp (agents respond with little work -> no contention). The default
aggregate goodput is dominated by the contention round, so it faithfully shows
the CC behavior; a residual ~6% agent answer-indecision (flip-flopping stages,
not the `[]` bug) leaves minor noise (e.g. saga's small N=12 dip). A fixed
synthetic reasoning delay (Option B) would remove this residual entirely.
