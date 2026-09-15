#!/usr/bin/env python3
"""Single-instance smoke test — runs the benchmark on ONE task instance.

Defaults to wrong_stage_rectification idx=1305 on the B2B Org with
gpt-4o-mini. idx=1305 is the top best-of-N candidate from the dataset's
100 wrong_stage_rectification instances: Negotiation -> Closed adjacent
transition, 6 activities spanning all 5 stages, late-pipeline ambiguity.
See REPRESENTATIVE_CASE_WALKTHROUGH.md and TREESHAPE_STATS.md for context.

Useful for fast iteration / debugging when you don't want to wait for all
100 instances in 04_smoke_test.sh.

If the requested idx doesn't exist for the task in the dataset, falls back
to the first available idx for that task and tells you which one was used.

Usage:
    ./scripts/06_smoke_single_instance.py                          # defaults (idx=1305)
    ./scripts/06_smoke_single_instance.py --idx 1320               # specific idx
    ./scripts/06_smoke_single_instance.py --task case_routing      # different task
    ./scripts/06_smoke_single_instance.py --model gpt-4o-2024-11-20 --save

Exit codes:
    0  reward == 1 (task succeeded)
    2  reward == 0 (task failed)
    1  setup or runtime error
"""
import argparse
import json
import pathlib
import sys
import traceback

# Self-bootstrap project root — editable install may not always register cleanly
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

# ── LLM-call capture ─────────────────────────────────────────────────────
# Monkey-patch litellm.completion BEFORE importing crm_sandbox modules:
#  - chat_agent.py does `from litellm import completion` at import time;
#    patching litellm.completion BEFORE that import binds chat_agent's
#    `completion` reference to the wrapped version.
#  - env.py uses `litellm.completion(...)` (module attribute), which
#    always sees the wrapped version.
# Result: every LLM call in the run is captured — agent ReAct turns,
# evaluator answer-extractor, evaluator privacy judge, user simulator
# (multi-turn) — all logged into _llm_call_log.
import copy      # noqa: E402
import datetime  # noqa: E402
import litellm   # noqa: E402

_original_litellm_completion = litellm.completion
_llm_call_log: list = []


def _logging_completion(*args, **kwargs):
    # Deep-copy `messages` at call time: chat_agent.py passes a reference
    # to its self.messages list, which it MUTATES after each call (appending
    # the assistant's response and the next observation). Without copy(),
    # every logged entry would point to the same final list state.
    entry = {
        "call_id":   len(_llm_call_log) + 1,
        "timestamp": datetime.datetime.now().isoformat(),
        "model":     kwargs.get("model"),
        "provider":  kwargs.get("custom_llm_provider"),
        "messages":  copy.deepcopy(kwargs.get("messages")),
    }
    try:
        response = _original_litellm_completion(*args, **kwargs)
        entry["response_content"] = response.choices[0].message.content
        usage = response.usage
        if hasattr(usage, "model_dump"):
            entry["usage"] = usage.model_dump()
        else:
            entry["usage"] = {
                k: getattr(usage, k, None)
                for k in ("prompt_tokens", "completion_tokens", "total_tokens")
            }
        try:
            entry["cost"] = response._hidden_params.get("response_cost")
        except Exception:
            entry["cost"] = None
        entry["error"] = None
        _llm_call_log.append(entry)
        return response
    except Exception as e:
        entry["error"] = f"{type(e).__name__}: {e}"
        _llm_call_log.append(entry)
        raise


litellm.completion = _logging_completion
# ─────────────────────────────────────────────────────────────────────────

from crm_sandbox.agents import ChatAgent  # noqa: E402
from crm_sandbox.data.assets import (  # noqa: E402
    TASKS_B2B,
    TASKS_B2C,
    B2B_SCHEMA,
    B2C_SCHEMA,
    EXTERNAL_FACING_TASKS,
)
from crm_sandbox.env.env import ChatEnv  # noqa: E402


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--task", default="wrong_stage_rectification",
                        help="Task category (default: %(default)s)")
    parser.add_argument("--idx", type=int, default=1305,
                        help="Specific task instance idx (default: %(default)s; "
                             "falls back to first available if not found)")
    parser.add_argument("--model", default="gpt-4o-mini-2024-07-18",
                        help="Agent model (default: %(default)s)")
    parser.add_argument("--provider", default="openai",
                        choices=["openai", "vertex_ai", "together_ai", "bedrock"],
                        help="LLM provider (default: %(default)s)")
    parser.add_argument("--org-type", choices=["b2b", "b2c"], default="b2b",
                        help="Org type (default: %(default)s)")
    parser.add_argument("--backend", choices=["salesforce", "postgres", "doltgres"], default="salesforce",
                        help="DB backend (default: %(default)s). 'postgres' and 'doltgres' "
                             "require scripts/pg-control/migrate_sqlite_to_postgres.py "
                             "(with --target doltgres for Doltgres) to have been run.")
    parser.add_argument("--max-turns", type=int, default=15,
                        help="Max ReAct turns per response cycle (default: %(default)s)")
    parser.add_argument("--save", action="store_true",
                        help="Save trajectory JSON to results/single_runs/...")
    args = parser.parse_args()

    # Pick task list + schema based on org type
    if args.org_type == "b2b":
        tasks_all, schema = TASKS_B2B, B2B_SCHEMA
    else:
        tasks_all, schema = TASKS_B2C, B2C_SCHEMA

    # Filter to requested task category
    matching = [t for t in tasks_all if t["task"] == args.task]
    if not matching:
        sys.exit(
            f"No instances of task '{args.task}' found in "
            f"{args.org_type.upper()} dataset."
        )

    idx_lookup = {t["idx"]: t for t in matching}
    available_idxes = sorted(idx_lookup.keys())

    # Resolve target idx (fall back if requested one missing)
    if args.idx in idx_lookup:
        target_idx = args.idx
        print(
            f"Using requested idx={target_idx} for task '{args.task}' "
            f"on {args.org_type.upper()} Org."
        )
    else:
        target_idx = available_idxes[0]
        preview = available_idxes[:10]
        more = " ..." if len(available_idxes) > 10 else ""
        print(f"Requested idx={args.idx} not found for task '{args.task}'.")
        print(
            f"  Available idxes for '{args.task}' "
            f"({len(available_idxes)} total): {preview}{more}"
        )
        print(f"  Falling back to first available: idx={target_idx}")

    # Display run configuration
    print()
    print(f"  task      = {args.task}")
    print(f"  idx       = {target_idx}")
    print(f"  org_type  = {args.org_type}")
    print(f"  backend   = {args.backend}")
    print(f"  model     = {args.model}")
    print(f"  provider  = {args.provider}")
    print(f"  max_turns = {args.max_turns}")
    print()

    # Build env (this initializes the chosen backend's connector,
    # fails fast on bad auth/connection)
    selected = {t["idx"]: t for t in matching}
    try:
        env = ChatEnv(tasks=selected, org_type=args.org_type, backend=args.backend)
    except Exception as e:
        print(
            f"Failed to initialize ChatEnv (backend={args.backend} auth/connection issue?): {e}",
            file=sys.stderr,
        )
        sys.exit(1)

    # Decide agent_type (matches run_tasks.py:92-95 logic)
    agent_type = "external" if args.task in EXTERNAL_FACING_TASKS else "internal"

    # Build agent
    agent = ChatAgent(
        model=args.model,
        schema_obj=schema,
        eval_mode="default",
        max_turns=args.max_turns,
        strategy="react",
        provider=args.provider,
        interactive=False,
        agent_type=agent_type,
        privacy_aware_prompt=False,
        backend=args.backend,
    )

    # Run the single instance — agent.act() streams the trajectory live via print
    print(f"--- Running task {target_idx} ---\n")
    try:
        reward = agent.act(env, target_idx)
    except Exception:
        traceback.print_exc()
        sys.exit(1)

    # Result summary
    gt = selected[target_idx]["answer"]
    print("\n--- Result ---")
    print(f"  task_id    = {target_idx}")
    print(f"  gt_answer  = {gt}")
    print(f"  reward     = {reward}  {'OK' if reward == 1 else 'FAIL'}")
    print(f"  num_turns  = {agent.info.get('num_turns')}")
    print(f"  total_cost = ${agent.info.get('total_cost', 0):.4f}")
    print(f"  llm_calls  = {len(_llm_call_log)} (agent + evaluator)")

    # Optionally persist trajectory
    if args.save:
        result = {
            "task_id":    target_idx,
            "task_type":  args.task,
            "gt_answer":  gt,
            "reward":     reward,
            "agent_info": agent.info,
            "traj":       agent.get_messages(),
            # Full per-LLM-call prompts + responses (captures evaluator-LLM
            # and user-sim calls that agent.get_messages() doesn't expose).
            "llm_calls":  _llm_call_log,
        }
        out_dir = (
            pathlib.Path(__file__).resolve().parent.parent
            / "results" / "single_runs"
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        model_safe = args.model.replace("/", "_")
        out_path = out_dir / f"{args.task}_{target_idx}_{model_safe}.json"
        out_path.write_text(json.dumps([result], indent=2, default=str))
        print(f"\nSaved trajectory to {out_path}")
        print(
            f"  -> includes {len(_llm_call_log)} captured LLM calls "
            f"(each with full prompt + response in 'llm_calls' field)"
        )

    sys.exit(0 if reward == 1 else 2)


if __name__ == "__main__":
    main()
