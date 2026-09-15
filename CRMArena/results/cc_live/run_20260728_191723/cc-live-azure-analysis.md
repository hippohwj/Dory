# Live-LLM CC baselines on Azure OpenAI (rate-limit ceiling removed)

Re-run of the CC baseline sweep (`scripts/09_cc_live_experiment.py`) against an
**Azure OpenAI** `gpt-4o-mini` deployment (2.71M TPM) instead of the OpenAI
account tier. Purpose: remove the rate-limit ceiling that capped the earlier
run (`results/cc_live/run_20260611_142541`) and confirm whether saga throughput
scales with concurrency once the LLM budget is no longer the bottleneck.

## Setup

- Model `azure/gpt-4o-mini` (version 2024-07-18, same snapshot as the OpenAI
  run), provider routed via litellm `azure/` prefix + `AZURE_*` env vars.
- Deployment quota: **2,712,000 TPM / 27,120 RPM** (Global Standard).
- N in {1, 3, 5, 8, 12}, **rounds = 1** (single burst per datapoint, for speed;
  trends are driven by N, not rounds), max_retries 8, hot set = 4 opportunities
  (cached, same as prior run), temperature 0.
- Metrics as before: goodput = completed txns/s; end-to-end latency; tokens per
  completed txn (incl. OCC retry waste); abort rate = failed/total attempts.

## Results

| mode | N | goodput/s | avg lat (s) | p90 (s) | tokens/txn | abort | retries |
|------|---|-----------|-------------|---------|------------|-------|---------|
| saga | 1 | 0.159 | 6.3 | 6.3 | 22.2k | 0.00 | 0.00 |
| saga | 3 | 0.464 | 6.3 | 6.5 | 22.2k | 0.00 | 0.00 |
| saga | 5 | 0.736 | 6.4 | 6.8 | 22.2k | 0.00 | 0.00 |
| saga | 8 | 0.858 | 7.3 | 9.3 | 24.5k | 0.00 | 0.00 |
| saga | 12 | **1.290** | 7.0 | 8.3 | 23.0k | 0.00 | 0.00 |
| pcc | 1 | 0.107 | 9.3 | 9.3 | 31.8k | 0.00 | 0.00 |
| pcc | 3 | 0.093 | 21.8 | 32.4 | 40.5k | 0.00 | 0.00 |
| pcc | 5 | 0.117 | 23.5 | 42.9 | 29.3k | 0.00 | 0.00 |
| pcc | 8 | 0.103 | 34.4 | 77.7 | 33.2k | 0.00 | 0.00 |
| pcc | 12 | 0.072 | **83.8** | 145.8 | 45.7k | 0.00 | 0.00 |
| occ | 1 | 0.188 | 5.3 | 5.3 | 22.2k | 0.00 | 0.00 |
| occ | 3 | 0.217 | 10.8 | 13.8 | 38.7k | 0.40 | 0.67 |
| occ | 5 | 0.244 | 13.1 | 20.5 | 43.6k | 0.50 | 1.00 |
| occ | 8 | 0.210 | 18.3 | 38.1 | **66.9k** | 0.58 | 1.38 |
| occ | 12 | 0.421 | 14.7 | 27.5 | 50.9k | 0.56 | 1.25 |

## Findings

1. **Saga now scales monotonically** - goodput 0.16 -> 0.46 -> 0.74 -> 0.86 ->
   1.29 with flat ~6-7s latency and 0 aborts. On the OpenAI run the same curve
   turned over (0.12 -> 0.12, latency 8 -> 49s). This is the direct
   confirmation that the earlier turnover was the OpenAI **rate limit**, not
   saga: with headroom (2.71M TPM), saga's no-lock / no-abort design lets
   throughput rise with concurrency.

2. **PCC degrades by blocking** - 0 aborts throughout, but latency climbs to
   **83.8s (p90 145.8s) at N=12** as workers serialize through the `FOR UPDATE`
   lock held across each agent's reasoning; goodput stays pinned at ~0.07-0.12.
   Higher TPM does not help - this is lock contention, not rate limiting.

3. **OCC wastes work re-running the agent** - abort rate rises 0 -> 0.58 and
   tokens per completed txn balloon to **~67k at N=8** (vs saga's ~24k) as each
   9007 conflict re-runs the whole agent. Retries average up to 1.38/workflow.

## Caveats

- **rounds = 1** (single burst per datapoint) trades sample count for speed, so
  goodput/token points are noisier than the OpenAI rounds=3 run - see the OCC
  goodput bump at N=12 (0.42) and the pcc token wiggle. The **directional
  trends** (saga scales, pcc blocks, occ aborts/wastes) are robust; re-run at
  `--rounds 2/3` for smoother curves if needed.
- **N=12 sits near the TPM ceiling** (~2M needed vs 2.71M provisioned), so that
  point can carry a small residual rate-limit component. Request more quota for
  a perfectly clean N=12 / to extend to N=20.
- Correctness (`correctness_rate`) still varies with gpt-4o-mini non-determinism
  and is decoupled from the throughput metrics by design (goodput counts
  completed transactions).

## Compared to the OpenAI run (`run_20260611_142541`)

| | OpenAI (rate-limited) | Azure (2.71M TPM) |
|--|----------------------|-------------------|
| saga latency @ N=8 | 49.3s | 6.6-7.3s |
| saga goodput trend | turns over (~0.12 flat) | monotonic 0.16 -> 1.29 |
| pcc / occ behavior | same shape, latency inflated by shared backoff | clean: pcc blocks, occ aborts |
