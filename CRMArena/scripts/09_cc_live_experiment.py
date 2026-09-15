#!/usr/bin/env python3
"""Live-LLM concurrency-control (CC) baseline experiment.

Adapts the AoDBench long-transaction-vs-saga benchmark
(/home/hippo/AoDDemo/AoDBench/benchmarks/README.md) to CRMArena's
``wrong_stage_rectification_update`` task. A live agent runs the task
end-to-end; the ONLY thing that differs across the three baselines is how the
agent's DB calls are wrapped into transactions on a shared TiDB instance:

  occ  - Long transaction, TiDB OPTIMISTIC. Conflict at commit -> re-run the
         whole agent (LLM calls re-spent -> token waste).
  pcc  - Long transaction, TiDB PESSIMISTIC + up-front SELECT ... FOR UPDATE.
         Concurrent workers block (serialize) instead of aborting.
  saga - Per-statement autocommit + compensation. The UPDATE commits in ms and
         releases its lock immediately; no lock held across LLM reasoning.

Contention is generated AoDBench-style: a small hot set of opportunities is
sampled Zipfian, and N concurrent workers run the full agent on them. When two
workers land on the same opportunity, occ aborts/re-runs, pcc blocks, saga
proceeds. Every worker commits independently (this is NOT self-consistency /
best-of-N; there is no voting or winner-only-commit).

Metrics (per (mode, N) datapoint), mirroring AoDBench plus a token axis:
  - goodput            successful workflows / wall time
  - avg / p90 latency  end-to-end per successful workflow (incl. retries)
  - avg tokens         end-to-end LLM tokens per successful workflow
  - abort rate         failed_attempts / total_attempts
  - retries, compensations, total/wasted tokens

This is fully additive: it does not touch 08a/08b, trial_workspace.py, or the
existing connectors. Output goes to results/cc_live/.

Usage:
    # first run: selects + caches the hot set, then sweeps N
    ./scripts/09_cc_live_experiment.py --batch-size 20 --n-values 1,5,10,20
    # quick smoke
    ./scripts/09_cc_live_experiment.py --smoke
    # re-pick the hot set (e.g. after changing --hot-set-size)
    ./scripts/09_cc_live_experiment.py --reselect
    # re-render figures from an existing run's raw.json
    ./scripts/09_cc_live_experiment.py --render-only results/cc_live/run_XX…
"""
import argparse
import csv
import datetime
import glob
import json
import os
import pathlib
import random
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

# ─── Rate-limit resilience ──────────────────────────────────────────────
# Wrap litellm.completion to retry transient rate-limit / network errors with
# exponential backoff + jitter. This must run BEFORE crm_sandbox.agents is
# imported: chat_agent.py does `from litellm import completion` at module load,
# so patching litellm.completion now binds the agent (and env.py's
# litellm.completion calls) to the wrapped version - WITHOUT editing chat_agent.
# It is NOT a concurrency throttle: a call only sleeps if it actually gets a
# 429, so per-workflow timing stays natural at the chosen N<=8.
import litellm  # noqa: E402

_orig_completion = litellm.completion
_RETRYABLE = ("RateLimit", "Timeout", "APIConnection",
              "ServiceUnavailable", "InternalServerError")


def _retrying_completion(*args, **kwargs):
    delay = 2.0
    last = None
    for _ in range(9):                       # up to 8 retries
        try:
            return _orig_completion(*args, **kwargs)
        except Exception as e:
            if any(tag in type(e).__name__ for tag in _RETRYABLE):
                last = e
                time.sleep(delay * (0.7 + 0.6 * random.random()))  # jitter
                delay = min(delay * 2, 30.0)
                continue
            raise
    if last:
        raise last


litellm.completion = _retrying_completion
# ────────────────────────────────────────────────────────────────────────

from crm_sandbox.agents import ChatAgent  # noqa: E402
from crm_sandbox.data.assets import TASKS_B2B, B2B_SCHEMA  # noqa: E402
from crm_sandbox.data.task_variants import (  # noqa: E402
    WRONG_STAGE_RECTIFICATION_UPDATE,
    derive_update_variants,
)
from crm_sandbox.env.env import ChatEnv  # noqa: E402
from crm_sandbox.env.cc_connector import (  # noqa: E402
    TiDBReadConnector,
    TransactionalTiDBConnector,
    snapshot_opp_stages,
    restore_opp_stages,
    err_code,
)

MODES = ["saga", "pcc", "occ"]
_REAL_STDOUT = sys.stdout  # captured before any stdout redirect


def progress(*a, **k):
    """Print to the real stdout even while agent output is redirected."""
    print(*a, **k, file=_REAL_STDOUT, flush=True)


def _backoff(attempt, base, cap):
    wait = min(base * (2 ** attempt), cap)
    # small jitter so OCC retries don't deterministically re-collide
    time.sleep(wait * (0.5 + random.random()))


# ── one workflow = one full agent run with retry/commit under a CC mode ──

def run_one_workflow(task, schema, model, provider, mode, org_type,
                     max_retries, backoff_base, backoff_cap, max_turns,
                     start_barrier=None):
    idx = task["idx"]
    opp_id = (task.get("metadata") or {}).get("opp_id")
    connector = TransactionalTiDBConnector(
        org_type=org_type, mode=mode, opp_id=opp_id
    )
    total_tokens = 0
    total_cost = 0.0
    attempts = 0
    retries = 0
    reward = 0
    committed = False
    last_code = None
    # All N workflows in a round start together so their transaction
    # lifetimes overlap (real contention), like AoDBench's 20 workers.
    if start_barrier is not None:
        try:
            start_barrier.wait(timeout=120)
        except Exception:
            pass
    t0 = time.perf_counter()
    try:
        for attempt in range(max_retries + 1):
            attempts += 1
            try:
                connector.begin_workflow()   # pcc may block here on the lock
            except Exception as e:
                last_code = err_code(e)
                retries += 1
                _backoff(attempt, backoff_base, backoff_cap)
                continue
            env = ChatEnv(
                tasks={idx: task}, org_type=org_type,
                backend="doltgres", connector=connector,
            )
            agent = ChatAgent(
                model=model, schema_obj=schema, eval_mode="default",
                max_turns=max_turns, strategy="react", provider=provider,
                interactive=False, agent_type="internal",
                privacy_aware_prompt=False, backend="doltgres",
            )
            try:
                reward = agent.act(env, idx)
            except Exception as e:
                print(f"[idx={idx} {mode}] agent.act raised: {e}")
                traceback.print_exc()
                reward = 0
            try:
                total_tokens += sum(
                    t for t in agent.info["usage"]["total_tokens"] if t
                )
                total_cost += agent.info.get("total_cost", 0.0) or 0.0
            except Exception:
                pass
            if connector.commit_workflow():
                committed = True
                break
            # conflict / commit failure -> undo and retry the whole workflow
            last_code = connector.last_error_code
            connector.abort_workflow()
            retries += 1
            _backoff(attempt, backoff_base, backoff_cap)
    finally:
        connector.close()
    latency = time.perf_counter() - t0
    success = committed and (reward == 1)
    return {
        "idx": idx,
        "opp_id": opp_id,
        "mode": mode,
        "attempts": attempts,
        "retries": retries,
        "committed": committed,
        "reward": reward,
        "success": success,
        "aborted": (not committed),
        "latency_s": latency,
        "total_tokens": total_tokens,
        "total_cost": total_cost,
        "compensations": connector.compensations,
        "last_error_code": last_code,
    }


def aggregate(mode, N, batch_size, wall_s, records):
    # "committed" = the workflow's transaction completed (the CC-relevant
    # outcome, analogous to AoDBench's no-abort completion). "correct" =
    # committed AND the agent set the ground-truth stage (reward==1).
    # Throughput/latency/tokens are measured over completed transactions so
    # the CC comparison is not muddied by the live agent's (non-deterministic)
    # answer accuracy, which is identical in expectation across modes.
    committed = [r for r in records if r["committed"]]
    correct = [r for r in records if r["success"]]
    lat = sorted(r["latency_s"] for r in committed)
    total_attempts = sum(r["attempts"] for r in records)
    failed_attempts = sum(r["retries"] for r in records)
    total_tokens = sum(r["total_tokens"] for r in records)

    def p90(xs):
        if not xs:
            return 0.0
        i = max(int(len(xs) * 0.9 + 0.999) - 1, 0)  # ceil(0.9*n)-1
        return xs[min(i, len(xs) - 1)]

    return {
        "mode": mode,
        "N": N,
        "total_workflows": len(records),
        "wall_time_s": wall_s,
        "committed_count": len(committed),
        "correct_count": len(correct),
        "aborted_count": sum(1 for r in records if r["aborted"]),
        "goodput_per_s": (len(committed) / wall_s) if wall_s > 0 else 0.0,
        "avg_latency_s": (sum(lat) / len(lat)) if lat else 0.0,
        "p90_latency_s": p90(lat),
        # tokens per completed transaction, INCLUDING tokens wasted on aborted
        # retries (this is where OCC's re-runs show up).
        "avg_tokens_committed": (total_tokens / len(committed)) if committed else 0.0,
        "total_tokens": total_tokens,
        "avg_retries": (sum(r["retries"] for r in records) / len(records)) if records else 0.0,
        "abort_rate": (failed_attempts / total_attempts) if total_attempts else 0.0,
        "correctness_rate": (len(correct) / len(committed)) if committed else 0.0,
        "compensations": sum(r["compensations"] for r in records),
        "raw_records": records,
    }


def run_round(mode, N, opp_task, schema, args):
    """One round = N concurrent workflows on the SAME hot opportunity (already
    restored to its wrong state by the caller), released together via a
    barrier. This is the AoDBench hot-row contention unit: occ aborts/re-runs,
    pcc serializes through the lock, saga commits each in ms. Every workflow
    commits independently (not self-consistency)."""
    import threading
    barrier = threading.Barrier(N)
    records = []
    with ThreadPoolExecutor(max_workers=N) as pool:
        futs = [
            pool.submit(
                run_one_workflow, opp_task, schema, args.model, args.provider,
                mode, args.org, args.max_retries, args.backoff_base,
                args.backoff_cap, args.max_turns, barrier,
            )
            for _ in range(N)
        ]
        for fut in as_completed(futs):
            try:
                records.append(fut.result())
            except Exception as e:
                records.append({
                    "idx": opp_task["idx"], "opp_id": None, "mode": mode,
                    "attempts": 1, "retries": 0, "committed": False,
                    "reward": 0, "success": False, "aborted": True,
                    "latency_s": 0.0, "total_tokens": 0, "total_cost": 0.0,
                    "compensations": 0, "last_error_code": None,
                    "error": str(e),
                })
    return records


def run_datapoint(mode, N, round_opps, schema, args, read_conn, hot_orig):
    """Run args.rounds rounds; restore the round's opp to its wrong state
    before each round (excluded from the timed region)."""
    all_records = []
    wall = 0.0
    for opp_task in round_opps:
        oid = opp_task["metadata"]["opp_id"]
        restore_opp_stages(read_conn, {oid: hot_orig.get(oid)})
        tr = time.perf_counter()
        all_records += run_round(mode, N, opp_task, schema, args)
        wall += time.perf_counter() - tr
    return aggregate(mode, N, len(all_records), wall, all_records)


# ── hot-set selection ────────────────────────────────────────────────────

def select_hot_set(read_conn, schema, args):
    traj_dir = pathlib.Path(args.traj_dir)
    reward1 = set()
    for f in glob.glob(str(traj_dir / "*.json")):
        try:
            d = json.loads(pathlib.Path(f).read_text())
            if d.get("reward") == 1:
                reward1.add(int(d["task_id"]))
        except Exception:
            continue
    progress(f"hot-set: {len(reward1)} reward==1 candidates from {traj_dir}")

    base = [t for t in TASKS_B2B if t["task"] == "wrong_stage_rectification"]
    derived = derive_update_variants(base, read_conn, verbose=False)
    by_idx = {t["idx"]: t for t in derived}
    candidates = [by_idx[i] for i in sorted(reward1) if i in by_idx]
    progress(f"hot-set: {len(candidates)} candidates also derivable on TiDB")

    cand_opp_ids = [t["metadata"]["opp_id"] for t in candidates]
    originals = snapshot_opp_stages(read_conn, cand_opp_ids)

    hot, hot_orig = [], {}
    for t in candidates[:args.max_candidates]:
        oid = t["metadata"]["opp_id"]
        restore_opp_stages(read_conn, {oid: originals.get(oid)})
        res = run_one_workflow(
            t, schema, args.model, args.provider, "saga", args.org,
            max_retries=0, backoff_base=args.backoff_base,
            backoff_cap=args.backoff_cap, max_turns=args.max_turns,
        )
        progress(f"  validate idx={t['idx']} oid={oid} "
                 f"reward={res['reward']} success={res['success']}")
        # restore back to the wrong state regardless of outcome
        restore_opp_stages(read_conn, {oid: originals.get(oid)})
        if res["success"]:
            hot.append(t)
            hot_orig[oid] = originals.get(oid)
        if len(hot) >= args.hot_set_size:
            break
    return hot, hot_orig


def load_or_select_hot_set(read_conn, schema, args, cache_path):
    if cache_path.exists() and not args.reselect:
        d = json.loads(cache_path.read_text())
        progress(f"hot-set: loaded {len(d['tasks'])} from {cache_path}")
        return d["tasks"], d["original_stages"]
    progress("hot-set: selecting (validating candidates live on TiDB)…")
    hot, hot_orig = select_hot_set(read_conn, schema, args)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps({
        "selected_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "model": args.model,
        "tasks": hot,
        "original_stages": hot_orig,
    }, indent=2, default=str))
    progress(f"hot-set: selected {len(hot)} -> {cache_path}")
    return hot, hot_orig


# ── figure ────────────────────────────────────────────────────────────────

def render_figure(rows, out_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    modes = sorted({r["mode"] for r in rows}, key=lambda m: MODES.index(m) if m in MODES else 99)
    ns = sorted({r["N"] for r in rows})
    colors = {"saga": "#2ca02c", "pcc": "#1f77b4", "occ": "#d62728"}
    labels = {"saga": "Saga", "pcc": "Long-txn PCC", "occ": "Long-txn OCC"}

    def series(mode, key):
        bym = {r["N"]: r[key] for r in rows if r["mode"] == mode}
        return [bym.get(n, 0.0) for n in ns]

    fig, ax = plt.subplots(2, 2, figsize=(12, 9))
    panels = [
        ("goodput_per_s", "Goodput (completed txns / s)", ax[0][0]),
        ("avg_latency_s", "Avg end-to-end latency (s)", ax[0][1]),
        ("avg_tokens_committed", "Avg tokens / completed txn (incl. retry waste)", ax[1][0]),
        ("abort_rate", "Abort rate (failed/total attempts)", ax[1][1]),
    ]
    for key, title, a in panels:
        for m in modes:
            a.plot(ns, series(m, key), marker="o",
                   color=colors.get(m), label=labels.get(m, m))
        a.set_title(title)
        a.set_xlabel("Concurrency N")
        a.set_xticks(ns)
        a.grid(True, alpha=0.3)
        a.legend()
    fig.suptitle("Live-LLM CC baselines on wrong_stage_rectification_update "
                 "(TiDB; OCC vs PCC vs Saga)", fontsize=13)
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig.savefig(out_path, dpi=130)
    plt.close(fig)


SUMMARY_COLS = [
    "mode", "N", "total_workflows", "wall_time_s", "committed_count",
    "correct_count", "aborted_count", "goodput_per_s", "avg_latency_s",
    "p90_latency_s", "avg_tokens_committed", "total_tokens", "avg_retries",
    "abort_rate", "correctness_rate", "compensations",
]


def write_outputs(run_dir, config, rows):
    (run_dir / "config.json").write_text(json.dumps(config, indent=2, default=str))
    raw = {f"{r['mode']}_N{r['N']}": r for r in rows}
    (run_dir / "raw.json").write_text(json.dumps(raw, indent=2, default=str))
    with open(run_dir / "summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_COLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in SUMMARY_COLS})
    render_figure(rows, run_dir / "figure.png")


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="gpt-4o-mini-2024-07-18")
    p.add_argument("--provider", default="openai")
    p.add_argument("--org", default="b2b", choices=["b2b", "b2c"])
    p.add_argument("--n-values", default="1,3,5,8")
    p.add_argument("--modes", default=",".join(MODES))
    p.add_argument("--rounds", type=int, default=3,
                   help="rounds per datapoint; each round = N concurrent "
                        "workflows on one hot opportunity (restored to wrong)")
    p.add_argument("--hot-set-size", type=int, default=4)
    p.add_argument("--zipf-theta", type=float, default=0.9)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--max-retries", type=int, default=8)
    p.add_argument("--max-turns", type=int, default=15)
    p.add_argument("--backoff-base", type=float, default=0.001)
    p.add_argument("--backoff-cap", type=float, default=0.05)
    p.add_argument("--max-candidates", type=int, default=24,
                   help="cap on candidates validated during hot-set selection")
    p.add_argument("--traj-dir",
                   default="trajectories/wrong_stage_rectification_update/b2b")
    p.add_argument("--output-dir", default="results/cc_live")
    p.add_argument("--reselect", action="store_true",
                   help="re-pick the hot set even if a cache exists")
    p.add_argument("--reset-first", action="store_true",
                   help="run reset_tidb.sh (drop + re-migrate) before the sweep "
                        "for a pristine fixture (undoes any prior corruption)")
    p.add_argument("--quiet", action="store_true", default=True)
    p.add_argument("--no-quiet", dest="quiet", action="store_false")
    p.add_argument("--smoke", action="store_true",
                   help="tiny config: N=2, batch=4, hot-set=2")
    p.add_argument("--render-only", metavar="RUN_DIR",
                   help="re-render figure from an existing run's raw.json")
    args = p.parse_args()

    if args.render_only:
        rd = pathlib.Path(args.render_only)
        raw = json.loads((rd / "raw.json").read_text())
        rows = list(raw.values())
        render_figure(rows, rd / "figure.png")
        progress(f"re-rendered {rd / 'figure.png'}")
        return

    if args.smoke:
        args.n_values = "1,3"
        args.rounds = 2
        args.hot_set_size = 2
        args.max_retries = 4

    n_values = [int(x) for x in args.n_values.split(",") if x.strip()]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]

    # Azure OpenAI routing: model="azure/<deployment>" is served via the
    # AZURE_* env vars (litellm routes on the prefix, so chat_agent.py needs no
    # change and provider stays "openai" to avoid its non-openai sleep). Fail
    # fast if a var is missing rather than dying mid-sweep.
    if args.model.startswith("azure/"):
        missing = [v for v in ("AZURE_API_KEY", "AZURE_API_BASE",
                               "AZURE_API_VERSION") if not os.environ.get(v)]
        if missing:
            sys.exit(f"--model {args.model} needs env var(s): "
                     f"{', '.join(missing)} (set them in .env)")
        progress(f"Azure endpoint {os.environ.get('AZURE_API_BASE')} "
                 f"(api-version {os.environ.get('AZURE_API_VERSION')})")

    out_root = pathlib.Path(args.output_dir)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = out_root / f"run_{stamp}"
    run_dir.mkdir(parents=True, exist_ok=True)

    # Redirect agent stdout (very chatty under concurrency) to a log file;
    # progress() still writes to the real terminal.
    log_fh = None
    if args.quiet:
        log_fh = open(run_dir / "agent.log", "w")
        sys.stdout = log_fh

    progress(f"=== 09 CC live experiment -> {run_dir} ===")
    progress(f"model={args.model} modes={modes} N={n_values} "
             f"rounds={args.rounds} hot_set={args.hot_set_size}")

    if args.reset_first:
        progress("Resetting TiDB (drop + re-migrate) before run...")
        r = subprocess.run(["bash", "scripts/pg-control/reset_tidb.sh"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            progress(f"reset_tidb.sh FAILED (rc={r.returncode}):\n"
                     f"{(r.stderr or r.stdout)[-1500:]}")
            if log_fh:
                sys.stdout = _REAL_STDOUT
                log_fh.close()
            sys.exit(1)
        progress("reset done (fixture is pristine).")

    read_conn = TiDBReadConnector(org_type=args.org)
    schema = B2B_SCHEMA

    cache_path = out_root / "hot_set.json"
    hot_tasks, hot_orig = load_or_select_hot_set(read_conn, schema, args, cache_path)
    if not hot_tasks:
        progress("ERROR: empty hot set; nothing to run.")
        return
    if len(hot_tasks) < args.hot_set_size:
        progress(f"WARN: hot set has {len(hot_tasks)} < requested "
                 f"{args.hot_set_size}")

    # Fail fast if any hot-set opportunity is missing from the DB (e.g. deleted
    # by a prior run's agent). Silent corruption would zero out that opp's
    # contention and dilute every datapoint.
    missing = []
    for t in hot_tasks:
        oid = (t.get("metadata") or {}).get("opp_id")
        rows, st = read_conn.run_query(
            f"SELECT id FROM opportunity WHERE id = '{oid}'")
        if st != 1 or not rows:
            missing.append(oid)
    if missing:
        progress(f"ERROR: hot-set opportunities missing from DB: {missing}. "
                 f"Re-migrate with: bash scripts/pg-control/reset_tidb.sh")
        read_conn.close()
        if log_fh:
            sys.stdout = _REAL_STDOUT
            log_fh.close()
        sys.exit(1)

    # Zipfian sample of one hot opp per round; same round opps reused for every
    # (mode, N) so the comparison is fair.
    rng = random.Random(args.seed)
    weights = [1.0 / ((i + 1) ** args.zipf_theta) for i in range(len(hot_tasks))]
    round_opps = rng.choices(hot_tasks, weights=weights, k=args.rounds)
    round_idx_counts = {}
    for t in round_opps:
        round_idx_counts[t["idx"]] = round_idx_counts.get(t["idx"], 0) + 1
    progress(f"rounds ({args.rounds}) opp idx counts: {round_idx_counts}")

    rows = []
    for mode in modes:
        for N in n_values:
            t0 = time.perf_counter()
            agg = run_datapoint(mode, N, round_opps, schema, args,
                                read_conn, hot_orig)
            rows.append(agg)
            progress(
                f"[{mode} N={N}] goodput={agg['goodput_per_s']:.3f}/s "
                f"committed={agg['committed_count']}/{agg['total_workflows']} "
                f"correct={agg['correct_count']} "
                f"avg_lat={agg['avg_latency_s']:.1f}s "
                f"avg_tok={agg['avg_tokens_committed']:.0f} "
                f"abort={agg['abort_rate']:.2f} "
                f"comp={agg['compensations']} "
                f"wall={agg['wall_time_s']:.1f}s "
                f"(dp {time.perf_counter()-t0:.1f}s)"
            )

    restore_opp_stages(read_conn, hot_orig)   # leave DB at canonical state
    read_conn.close()

    config = {
        "timestamp": stamp,
        "model": args.model,
        "provider": args.provider,
        "org": args.org,
        "modes": modes,
        "n_values": n_values,
        "rounds": args.rounds,
        "hot_set_size": len(hot_tasks),
        "hot_set_idx": [t["idx"] for t in hot_tasks],
        "zipf_theta": args.zipf_theta,
        "seed": args.seed,
        "max_retries": args.max_retries,
        "max_turns": args.max_turns,
        "round_idx_counts": round_idx_counts,
        "workflows_per_datapoint": "rounds * N",
    }
    write_outputs(run_dir, config, rows)

    if log_fh:
        sys.stdout = _REAL_STDOUT
        log_fh.close()
    progress(f"=== done -> {run_dir} (summary.csv, raw.json, figure.png) ===")


if __name__ == "__main__":
    main()
