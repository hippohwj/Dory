#!/usr/bin/env python3
"""Stage A of the Phase 5d concurrency experiment: generate one captured
SQL trajectory per task instance.

For each task instance:
  1. Create a fresh Doltgres branch from main (state isolation across captures)
  2. Open a branch-pinned connection wrapped in CapturingConnector
  3. Build ChatEnv + ChatAgent, run agent.act() at temperature=0
  4. Save the captured query sequence to
     trajectories/<task>/<org>/<idx>.json
  5. Drop the branch

Per Plan A (M=1 trajectory per instance, T=0 deterministic capture).
Instances run in parallel via ThreadPoolExecutor; each worker holds its
own short-lived master connection for branch ops so psycopg2 thread safety
isn't an issue.

The captured trajectory's `gap_before_s` field (LLM-thinking gap between
queries) and `sql` field are what Stage B (08b) replays. The
`duration_s_at_capture` field is reference-only.

Usage:
    ./scripts/08a_generate_trajectories.py                       # all instances, default settings
    ./scripts/08a_generate_trajectories.py --max-instances 5     # quick smoke test
    ./scripts/08a_generate_trajectories.py --parallel 10         # fewer concurrent workers

Output: trajectories/wrong_stage_rectification/b2b/<idx>.json (one per instance)
"""
import argparse
import datetime
import json
import os
import pathlib
import secrets
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

# Self-bootstrap project root
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

# ─── LLM-call instrumentation (Path X) ──────────────────────────────────
# Monkey-patch litellm.completion BEFORE crm_sandbox imports. chat_agent.py
# does `from litellm import completion` at module load time, so patching
# litellm.completion BEFORE that import binds chat_agent's `completion`
# reference to our wrapped version. env.py uses litellm.completion(...)
# directly (module attribute), which also picks up the patch.
#
# Per-thread state via threading.local so concurrent capture workers don't
# interleave each other's LLM-call records. Each worker resets its local
# `start_time` + `calls` list at the start of capture_one_instance() and
# reads them back after agent.act() completes.
#
# Purpose classification (agent vs evaluator) checks the first system
# message for the evaluator prompt's distinctive phrase. The two roles
# may use different models (default: agent=gpt-4o-mini, evaluator=
# gpt-4o-2024-08-06) but content-based classification is more robust to
# users passing --model that happens to match the evaluator default.
import litellm  # noqa: E402

_original_litellm_completion = litellm.completion
_llm_log_local = threading.local()
_EVAL_SYSPROMPT_FINGERPRINT = (
    "extracts specific information from text responses from an AI agent"
)


def _classify_llm_purpose(kwargs):
    messages = kwargs.get("messages") or []
    for m in messages:
        if isinstance(m, dict) and m.get("role") == "system":
            content = m.get("content") or ""
            return "evaluator" if _EVAL_SYSPROMPT_FINGERPRINT in content else "agent"
    return "agent"


def _logging_completion(*args, **kwargs):
    t0 = time.perf_counter()
    start_time = getattr(_llm_log_local, "start_time", None)
    response = _original_litellm_completion(*args, **kwargs)
    t1 = time.perf_counter()
    entry = {
        "purpose":             _classify_llm_purpose(kwargs),
        "model":               kwargs.get("model"),
        "started_at_offset_s": (t0 - start_time) if start_time is not None else 0.0,
        "duration_s":          t1 - t0,
    }
    try:
        usage = response.usage
        entry["prompt_tokens"] = getattr(usage, "prompt_tokens", None)
        entry["completion_tokens"] = getattr(usage, "completion_tokens", None)
    except Exception:
        entry["prompt_tokens"] = None
        entry["completion_tokens"] = None
    calls = getattr(_llm_log_local, "calls", None)
    if calls is None:
        calls = []
        _llm_log_local.calls = calls
    calls.append(entry)
    return response


litellm.completion = _logging_completion
# ────────────────────────────────────────────────────────────────────────

from crm_sandbox.agents import ChatAgent  # noqa: E402
from crm_sandbox.data.assets import (  # noqa: E402
    TASKS_B2B,
    TASKS_B2C,
    B2B_SCHEMA,
    B2C_SCHEMA,
    EXTERNAL_FACING_TASKS,
)
from crm_sandbox.env.env import ChatEnv  # noqa: E402
from crm_sandbox.env.doltgres_connector import DoltgresConnector  # noqa: E402
from crm_sandbox.env.capturing_connector import CapturingConnector  # noqa: E402
from crm_sandbox.data.task_variants import (  # noqa: E402
    WRONG_STAGE_RECTIFICATION_UPDATE,
    derive_update_variants,
)


# Lock to serialize stdout from worker threads so progress lines don't interleave
_print_lock = threading.Lock()


def safe_print(*args, **kwargs):
    with _print_lock:
        print(*args, **kwargs, flush=True)


def capture_one_instance(task, schema, agent_type, model, provider, max_turns,
                         output_path, run_id_prefix):
    """Capture one instance's trajectory. Each worker manages its own
    short-lived master Doltgres conns for branch ops + its own
    branch-pinned conn for queries.

    Path X (Phase 5d follow-up): also instruments LLM calls (via the
    module-level monkey-patch) and times branch create/destroy + the
    full pipeline, so the saved trajectory contains a comprehensive
    end-to-end breakdown for the new pipeline-breakdown figure.
    """
    idx = task["idx"]
    branch = f"stagea_{run_id_prefix}_t{idx}_{secrets.token_hex(2)}"

    # Reset per-worker LLM log. Threading.local ensures each worker
    # thread has independent state; start_time is the reference for
    # `started_at_offset_s` field on each captured LLM call.
    pipeline_t0 = time.perf_counter()
    _llm_log_local.start_time = pipeline_t0
    _llm_log_local.calls = []

    # Step 1: create branch from main (timed)
    branch_create_s = 0.0
    try:
        master = DoltgresConnector(org_type="b2b")
        t0 = time.perf_counter()
        master.branch_create(branch, from_branch="main")
        branch_create_s = time.perf_counter() - t0
        master.close()
    except Exception as e:
        safe_print(f"  [idx={idx}] FAIL branch_create: {e}")
        return {"idx": idx, "status": "branch_create_failed", "error": str(e)}

    # Step 2-4: agent run with captured connector
    captured_payload = None
    reward = None
    num_turns = None
    error_msg = None
    try:
        wrapped = DoltgresConnector(org_type="b2b", branch=branch)
        cap = CapturingConnector(wrapped)
        env = ChatEnv(
            tasks={idx: task}, org_type="b2b",
            backend="doltgres", connector=cap,
        )
        agent = ChatAgent(
            model=model,
            schema_obj=schema,
            eval_mode="default",
            max_turns=max_turns,
            strategy="react",
            provider=provider,
            interactive=False,
            agent_type=agent_type,
            privacy_aware_prompt=False,
            backend="doltgres",
        )
        reward = agent.act(env, idx)
        num_turns = agent.info.get("num_turns")
        captured_payload = cap.trajectory_payload()
        wrapped.close()
    except Exception as e:
        error_msg = f"{type(e).__name__}: {e}"
        traceback.print_exc()

    # Step 5: drop branch (timed). Always run, even on error, to avoid
    # leaving orphan branches.
    branch_destroy_s = 0.0
    try:
        master2 = DoltgresConnector(org_type="b2b")
        t0 = time.perf_counter()
        master2.branch_destroy(branch)
        branch_destroy_s = time.perf_counter() - t0
        master2.close()
    except Exception as e:
        safe_print(f"  [idx={idx}] WARN branch_destroy: {e}")

    if captured_payload is None:
        safe_print(f"  [idx={idx}] FAIL: {error_msg}")
        return {"idx": idx, "status": "agent_failed", "error": error_msg}

    # Path X: harvest the per-call LLM log (filled by _logging_completion
    # via the thread-local storage during agent.act). Snapshot before any
    # later code runs additional LLM calls on this thread.
    llm_calls = list(getattr(_llm_log_local, "calls", []))

    total_pipeline_seconds = time.perf_counter() - pipeline_t0

    # Derived roll-up by category. Mirrors the 5 categories the new
    # pipeline-breakdown figure stacks per-instance.
    db_query_total_s = sum(
        q.get("duration_s_at_capture", 0.0) or 0.0
        for q in captured_payload["queries"]
    )
    agent_llm_total_s = sum(
        c["duration_s"] for c in llm_calls if c["purpose"] == "agent"
    )
    evaluator_llm_total_s = sum(
        c["duration_s"] for c in llm_calls if c["purpose"] == "evaluator"
    )
    branch_ops_total_s = branch_create_s + branch_destroy_s
    accounted = (db_query_total_s + agent_llm_total_s
                 + evaluator_llm_total_s + branch_ops_total_s)
    overhead_s = max(total_pipeline_seconds - accounted, 0.0)

    # Step 6: write trajectory JSON
    record = {
        "task_id":      idx,
        "task_type":    task["task"],
        "org_type":     "b2b",
        "trial_idx":    0,  # Plan A: M=1
        "model":        model,
        "temperature":  0.0,
        "captured_at":  datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "reward":       reward,
        "num_turns":    num_turns,
        **captured_payload,
        # ── Path X additions (all reference-only; not used by Stage B replay) ──
        "llm_calls":               llm_calls,
        "branch_ops_at_capture": {
            "create_s":  branch_create_s,
            "destroy_s": branch_destroy_s,
        },
        "total_pipeline_seconds":  total_pipeline_seconds,
        "stage_summary_at_capture": {
            "db_query_total_s":      db_query_total_s,
            "branch_ops_total_s":    branch_ops_total_s,
            "agent_llm_total_s":     agent_llm_total_s,
            "evaluator_llm_total_s": evaluator_llm_total_s,
            "overhead_s":            overhead_s,
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(record, indent=2, default=str))

    safe_print(
        f"  [idx={idx}] OK reward={reward} turns={num_turns} "
        f"queries={captured_payload['num_queries']} "
        f"pipeline_s={total_pipeline_seconds:.2f} "
        f"(db={db_query_total_s:.3f} agent_llm={agent_llm_total_s:.2f} "
        f"eval_llm={evaluator_llm_total_s:.2f} branch={branch_ops_total_s:.3f})"
    )
    return {"idx": idx, "status": "ok", "reward": reward,
            "num_queries": captured_payload["num_queries"]}


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--task", default="wrong_stage_rectification",
                        help="Task category to capture (default: %(default)s)")
    parser.add_argument("--org", choices=["b2b", "b2c"], default="b2b",
                        help="Org type (default: %(default)s)")
    parser.add_argument("--model", default="gpt-4o-mini-2024-07-18",
                        help="Agent model (default: %(default)s)")
    parser.add_argument("--provider", default="openai",
                        choices=["openai", "vertex_ai", "together_ai", "bedrock"],
                        help="LLM provider (default: %(default)s)")
    parser.add_argument("--max-turns", type=int, default=15,
                        help="Max ReAct turns per response cycle (default: %(default)s)")
    parser.add_argument("--output-dir", default="trajectories",
                        help="Output root (default: %(default)s)")
    parser.add_argument("--max-instances", type=int, default=None,
                        help="Cap the number of instances captured (default: all)")
    parser.add_argument("--parallel", type=int, default=20,
                        help="Concurrent capture workers (default: %(default)s)")
    parser.add_argument("--skip-existing", action="store_true", default=True,
                        help="Skip instances whose trajectory file already exists (default: %(default)s)")
    parser.add_argument("--no-skip-existing", dest="skip_existing", action="store_false",
                        help="Re-capture even if a trajectory file exists")
    args = parser.parse_args()

    # Pick task list + schema
    if args.org == "b2b":
        tasks_all, schema = TASKS_B2B, B2B_SCHEMA
    else:
        tasks_all, schema = TASKS_B2C, B2C_SCHEMA

    # Variant-aware task selection. For the update variant, derive instances
    # at runtime from the original wrong_stage_rectification ones (no fork
    # of the HF dataset). The derivation queries the DB to filter out
    # instances where no UPDATE would be required.
    if args.task == WRONG_STAGE_RECTIFICATION_UPDATE:
        base = [t for t in tasks_all if t["task"] == "wrong_stage_rectification"]
        if not base:
            sys.exit(f"No instances of 'wrong_stage_rectification' found in "
                     f"{args.org.upper()} dataset; can't derive update variant.")
        print(f"Deriving {WRONG_STAGE_RECTIFICATION_UPDATE} from "
              f"{len(base)} wrong_stage_rectification instances...")
        # One-time DB connection for stagename lookups during derivation.
        # Closed before capture loop starts so it doesn't tie up a connection.
        derive_conn = DoltgresConnector(org_type=args.org)
        try:
            matching = derive_update_variants(base, derive_conn)
        finally:
            derive_conn.close()
        if not matching:
            sys.exit("All instances filtered out by derive_update_variants. "
                     "Check that the DB has data and that stagenames differ "
                     "from gt_answer for at least some instances.")
    else:
        matching = [t for t in tasks_all if t["task"] == args.task]
        if not matching:
            sys.exit(f"No instances of task '{args.task}' found in "
                     f"{args.org.upper()} dataset.")

    if args.max_instances is not None:
        matching = matching[:args.max_instances]

    agent_type = "external" if args.task in EXTERNAL_FACING_TASKS else "internal"
    run_id_prefix = secrets.token_hex(3)

    out_root = pathlib.Path(args.output_dir) / args.task / args.org

    # Filter out already-captured instances if --skip-existing
    to_capture = []
    skipped = 0
    for task in matching:
        out_path = out_root / f"{task['idx']}.json"
        if args.skip_existing and out_path.exists():
            skipped += 1
            continue
        to_capture.append((task, out_path))

    print(f"Task:       {args.task}")
    print(f"Org:        {args.org}")
    print(f"Model:      {args.model}")
    print(f"Parallel:   {args.parallel} workers")
    print(f"Run prefix: {run_id_prefix}")
    print(f"Output:     {out_root}/")
    print(f"Total instances:    {len(matching)}")
    print(f"  already captured: {skipped} (skipped)")
    print(f"  to capture:       {len(to_capture)}")
    print()

    if not to_capture:
        print("Nothing to do.")
        return

    results = []
    t_start = datetime.datetime.now()
    with ThreadPoolExecutor(max_workers=args.parallel) as pool:
        futures = {
            pool.submit(
                capture_one_instance,
                task, schema, agent_type,
                args.model, args.provider, args.max_turns,
                out_path, run_id_prefix,
            ): task["idx"]
            for task, out_path in to_capture
        }
        for fut in as_completed(futures):
            idx = futures[fut]
            try:
                results.append(fut.result())
            except Exception as e:
                safe_print(f"  [idx={idx}] worker crashed: {type(e).__name__}: {e}")
                results.append({"idx": idx, "status": "worker_crashed", "error": str(e)})

    t_end = datetime.datetime.now()

    # Summary
    ok = [r for r in results if r["status"] == "ok"]
    failed = [r for r in results if r["status"] != "ok"]
    reward_1 = [r for r in ok if r.get("reward") == 1]
    reward_0 = [r for r in ok if r.get("reward") == 0]

    print()
    print(f"=== Stage A complete ===")
    print(f"  elapsed:           {t_end - t_start}")
    print(f"  captured:          {len(ok)}")
    print(f"    reward=1:        {len(reward_1)}")
    print(f"    reward=0:        {len(reward_0)}")
    print(f"  failed:            {len(failed)}")
    for f in failed:
        print(f"    idx={f['idx']}: {f.get('status')} {f.get('error', '')[:120]}")
    print(f"  output dir:        {out_root}/")


if __name__ == "__main__":
    main()
