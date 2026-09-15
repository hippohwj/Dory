# Live-LLM CC baselines - clean run (data-integrity fixed), N={1,3,6,9,12}

Authoritative re-run after fixing a data-integrity bug that had silently
compromised every prior run: a confused agent had issued `DELETE FROM
opportunity WHERE id=...BGGjIAO` in an earlier run, permanently removing a
hot-set opportunity (idx 1280). Since the DB was not re-migrated between runs,
that opp read `[]` ("row not found") ever after, so 2 of every 3 rounds did no
UPDATE -> no contention -> diluted aggregates.

Fixes applied (commit 2e9e343): destructive-DML blocked in cc_connector;
fail-fast hot-set existence check; `--reset-first` (used here). Config: Azure
`gpt-4o-mini`, rounds=3, all 4 hot-set opps live so **all 3 rounds now contend**
(verified: pcc N=12 rounds 2-3 mean tokens 71k/34k, was 8.6k bail).

## Results

| mode | N | goodput/s | avg lat (s) | p90 (s) | tokens/txn | abort | retries |
|------|---|-----------|-------------|---------|------------|-------|---------|
| saga | 1 | 0.137 | 7.3 | 8.3 | 20.7k | 0.00 | 0.00 |
| saga | 3 | 0.311 | 8.1 | 15.6 | 26.6k | 0.00 | 0.00 |
| saga | 6 | 0.686 | 6.7 | 9.2 | 22.8k | 0.00 | 0.00 |
| saga | 9 | 1.025 | 7.2 | 9.6 | 24.3k | 0.00 | 0.00 |
| saga | 12 | 0.830 | 9.0 | 13.9 | 30.3k | 0.00 | 0.00 |
| pcc | 1 | 0.153 | 6.5 | 7.6 | 22.3k | 0.00 | 0.00 |
| pcc | 3 | 0.191 | 11.0 | 17.4 | 19.2k | 0.00 | 0.00 |
| pcc | 6 | 0.083 | 42.6 | 86.3 | 43.9k | 0.10 | 0.11 |
| pcc | 9 | 0.111 | 45.5 | 84.6 | 33.9k | 0.04 | 0.04 |
| pcc | 12 | 0.087 | **67.3** | 137.0 | 43.9k | 0.00 | 0.00 |
| occ | 1 | 0.160 | 6.2 | 7.1 | 22.2k | 0.00 | 0.00 |
| occ | 3 | 0.240 | 8.5 | 13.0 | 29.6k | 0.31 | 0.44 |
| occ | 6 | 0.295 | 11.7 | 19.9 | 41.2k | 0.50 | 1.00 |
| occ | 9 | 0.409 | 12.6 | 24.3 | 43.3k | **0.53** | 1.15 |
| occ | 12 | 0.777 | 10.2 | 13.3 | 34.2k | 0.43 | 0.75 |

## Findings under genuine sustained contention

- **OCC abort/token coupling is now visible** (previously masked by the deleted
  opp): abort rate rises 0 -> 0.53 and tokens/txn climb 22k -> 43k with N. OCC
  turns contention into aborts + re-run token waste, as expected.
- **OCC latency stays bounded** (~6-13s) despite the rising abort rate, because
  re-execution runs in parallel (non-blocking). Contention shows up in OCC's
  token bill, only mildly in its clock.
- **PCC blocks hard**: latency 6.5 -> 67.3s (p90 137s), goodput pinned
  ~0.08-0.19. A few small pcc aborts appear (0.04-0.10) from lock-wait/deadlock
  under all-round contention.
- **SAGA scales, cheapest**: goodput up to ~1.0, flat ~7-9s latency, 0 aborts.

## The OCC-vs-PCC crossover still does not appear (and why)

Even with genuine contention in all 3 rounds, **OCC still beats PCC** (occ ~12s
/ goodput 0.4 at N=9 vs pcc 45s / 0.11). The textbook crossover (PCC wins under
intense contention) requires OCC's aborts to cascade to ~N waves; here
**live-LLM latency jitter staggers the commits**, capping OCC retries at ~1
per workflow and keeping re-execution parallel. So OCC never enters the "wasteful
cascade" regime. Surfacing the crossover requires synchronized, fixed-duration
transactions - i.e. the **fixed-delay control (Option B)**.

## Status

This is the authoritative live-agent run; prior cc_live runs were diluted by the
deleted opp and should be read with that caveat. The destructive-DML guard +
existence check + `--reset-first` prevent recurrence.
