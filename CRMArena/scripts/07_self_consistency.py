#!/usr/bin/env python3
"""Self-consistency on a single task instance — N parallel ReAct trials with answer voting.

Strict port of DAIL-SQL's self-consistency mechanism (Gao et al. 2023):
  Phase 1: Sample N candidate trajectories at temperature > 0
           (analog of openai.ChatCompletion.create(n=N) in their ask_chat).
  Phase 2: Cluster trajectories by canonical answer via Evaluator.parse_answers
           (analog of clustering SQL candidates by execution result with result_eq).
  Phase 3: Pick the largest cluster's answer as the winner.
           Discard failed trials (None / empty parsed answers — analog of
           DAIL-SQL skipping SQLs whose execute flag is 'exception').

Defaults: N=12 trials, temperature=0.7, wrong_stage_rectification idx=1305,
gpt-4o-mini-2024-07-18 on the B2B Org.

The script monkey-patches litellm.completion to:
  (a) inject AGENT_TEMPERATURE into agent calls (matched by model name) so
      each trial samples different ReAct paths;
  (b) log every LLM call's full prompt + response for inspection.
Evaluator and user-sim calls (different model) keep their original
deterministic settings, so the answer-extractor remains stable across trials.

Branch-per-trial (Phase 5c-iii, --backend doltgres only):
  When backend=doltgres, each trial runs against its own throwaway branch
  forked from main (sc_<run_id>_t<n>). Writes the agent makes during one
  trial don't leak into other trials' state. After voting, the orchestrator
  drops ALL trial branches (decisions 6.2=C, 6.3=A, 6.4=B in the plan) so
  main is left untouched. The winning trial is identified by the lowest
  trial index in the winning cluster (decision 6.5=A).

Usage:
    ./scripts/07_self_consistency.py                          # defaults
    ./scripts/07_self_consistency.py --n 5                    # fewer trials
    ./scripts/07_self_consistency.py --temperature 1.0        # more diverse
    ./scripts/07_self_consistency.py --idx 1320 --save        # different instance + save
    ./scripts/07_self_consistency.py --backend doltgres       # branch-per-trial mode

Exit codes:
    0  sc_reward == 1 (winning answer matches ground truth)
    2  sc_reward == 0 (winning answer wrong or all trials failed)
    1  setup error
"""
import argparse
import collections
import copy
import datetime
import json
import pathlib
import secrets
import sys
import traceback

# Self-bootstrap project root (matches the pattern of 02_*, 06_*)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

# ── LLM-call capture + agent-temperature injection ───────────────────────
# Monkey-patch litellm.completion BEFORE importing crm_sandbox modules.
# chat_agent.py does `from litellm import completion` at import time; patching
# litellm.completion BEFORE that import binds chat_agent's `completion`
# reference to the wrapped version. env.py uses litellm.completion(...)
# directly (module attribute), which also sees the wrapped version.
import litellm  # noqa: E402

_original_litellm_completion = litellm.completion
_llm_call_log: list = []

# Set by main() once args are parsed. The patch only injects temperature
# for calls whose `model` matches AGENT_MODEL — evaluator + user-sim calls
# go through unmodified at temperature=0.
AGENT_MODEL = None
AGENT_TEMPERATURE = None


def _patched_completion(*args, **kwargs):
    # Inject temperature for agent calls only (matched by model name)
    if AGENT_MODEL is not None and kwargs.get("model") == AGENT_MODEL:
        kwargs["temperature"] = AGENT_TEMPERATURE

    # Log the call — deep-copy messages to capture at-call-time state,
    # not the mutated final list (see 06_smoke_single_instance.py for why).
    entry = {
        "call_id":     len(_llm_call_log) + 1,
        "timestamp":   datetime.datetime.now().isoformat(),
        "model":       kwargs.get("model"),
        "provider":    kwargs.get("custom_llm_provider"),
        "temperature": kwargs.get("temperature"),
        "messages":    copy.deepcopy(kwargs.get("messages")),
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


litellm.completion = _patched_completion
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


def count_soql(messages):
    """Count <execute> actions in agent's trajectory."""
    return sum(
        1 for m in messages
        if m["role"] == "assistant" and "<execute>" in m["content"]
    )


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
    parser.add_argument("--n", type=int, default=12,
                        help="Number of trials (default: %(default)s)")
    parser.add_argument("--temperature", type=float, default=0.7,
                        help="Sampling temperature for agent calls (default: %(default)s)")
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
                        help="Save full result JSON to results/sc_runs/...")
    args = parser.parse_args()

    # Plumb temperature injection into the monkey-patch
    global AGENT_MODEL, AGENT_TEMPERATURE
    AGENT_MODEL = args.model
    AGENT_TEMPERATURE = args.temperature

    # Pick task list + schema
    if args.org_type == "b2b":
        tasks_all, schema = TASKS_B2B, B2B_SCHEMA
    else:
        tasks_all, schema = TASKS_B2C, B2C_SCHEMA

    matching = [t for t in tasks_all if t["task"] == args.task]
    if not matching:
        sys.exit(
            f"No instances of task '{args.task}' found in "
            f"{args.org_type.upper()} dataset."
        )

    idx_lookup = {t["idx"]: t for t in matching}
    available_idxes = sorted(idx_lookup.keys())

    if args.idx in idx_lookup:
        target_idx = args.idx
        print(f"Using requested idx={target_idx} for task '{args.task}' "
              f"on {args.org_type.upper()} Org.")
    else:
        target_idx = available_idxes[0]
        preview = available_idxes[:10]
        more = " ..." if len(available_idxes) > 10 else ""
        print(f"Requested idx={args.idx} not found for task '{args.task}'.")
        print(f"  Available idxes ({len(available_idxes)} total): {preview}{more}")
        print(f"  Falling back to first available: idx={target_idx}")

    target_task = idx_lookup[target_idx]
    gt = target_task["answer"]

    # Display configuration
    print()
    print(f"  task          = {args.task}")
    print(f"  idx           = {target_idx}")
    print(f"  org_type      = {args.org_type}")
    print(f"  backend       = {args.backend}")
    print(f"  model         = {args.model}")
    print(f"  provider      = {args.provider}")
    print(f"  N trials      = {args.n}")
    print(f"  temperature   = {args.temperature}")
    print(f"  ground truth  = {gt}")
    print()

    # Build env(s). For non-branching backends we share one env across all
    # trials (env.reset clears per-trial state). For Doltgres we build a
    # fresh, branch-pinned env per trial in the loop below.
    selected = {t["idx"]: t for t in matching}
    agent_type = "external" if args.task in EXTERNAL_FACING_TASKS else "internal"

    # Branch-per-trial setup (Phase 5c-iii). Only Doltgres supports it; the
    # master connector stays pinned to main and is used only for branch
    # CREATE/DROP/LIST. Each trial gets its own branch-pinned connector.
    master_connector = None
    use_branching = False
    run_id = secrets.token_hex(3)  # 6-char hex like 'a1b2c3'
    created_branches: list = []
    shared_env = None

    if args.backend == "doltgres":
        from crm_sandbox.env.doltgres_connector import DoltgresConnector
        try:
            master_connector = DoltgresConnector(org_type=args.org_type)
        except Exception as e:
            print(f"Failed to open Doltgres master connection: {e}", file=sys.stderr)
            sys.exit(1)
        use_branching = master_connector.supports_branching()

    if not use_branching:
        try:
            shared_env = ChatEnv(tasks=selected, org_type=args.org_type, backend=args.backend)
        except Exception as e:
            print(f"Failed to initialize ChatEnv (backend={args.backend} auth/connection issue?): {e}",
                  file=sys.stderr)
            sys.exit(1)

    print(f"  run_id        = {run_id}")
    print(f"  use_branching = {use_branching}")
    print()

    trials = []
    winning_trial_info = None
    exit_code = 1  # set to 0/2 inside try after voting; 1 if we hit an early exception
    try:
        # ── Phase 1: sample N trajectories ──
        for t in range(args.n):
            print(f"--- Trial {t + 1}/{args.n} ---")

            # Per-trial env setup
            trial_connector = None
            if use_branching:
                branch_name = f"sc_{run_id}_t{t}"
                try:
                    master_connector.branch_create(branch_name, from_branch="main")
                    created_branches.append(branch_name)
                    print(f"  created branch '{branch_name}'")
                except Exception as e:
                    print(f"  ERROR creating branch: {e}")
                    trials.append({
                        "trial": t, "branch_name": branch_name,
                        "final_answer": None, "raw_response": None,
                        "num_soql": 0, "single_reward": 0,
                        "num_turns": None, "total_cost": 0,
                        "llm_calls": [], "error": f"branch_create failed: {e}",
                    })
                    continue
                from crm_sandbox.env.doltgres_connector import DoltgresConnector
                trial_connector = DoltgresConnector(
                    org_type=args.org_type, branch=branch_name
                )
                trial_env = ChatEnv(
                    tasks=selected, org_type=args.org_type,
                    backend=args.backend, connector=trial_connector,
                )
            else:
                branch_name = None
                trial_env = shared_env

            start_call_idx = len(_llm_call_log)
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
            try:
                reward = agent.act(trial_env, target_idx)
            except Exception:
                traceback.print_exc()
                reward = 0

            end_call_idx = len(_llm_call_log)
            end_reason = agent.info.get("end_reason") or {}
            parsed_answer = end_reason.get("parsed_answer")
            raw_response = end_reason.get("content")
            n_soql = count_soql(agent.get_messages())
            trial_calls = _llm_call_log[start_call_idx:end_call_idx]

            trials.append({
                "trial":         t,
                "branch_name":   branch_name,
                "final_answer":  parsed_answer,
                "raw_response":  raw_response,
                "num_soql":      n_soql,
                "single_reward": reward,
                "num_turns":     agent.info.get("num_turns"),
                "total_cost":    agent.info.get("total_cost"),
                "llm_calls":     trial_calls,
            })

            print(f"  -> reward={reward}  parsed={parsed_answer}  num_soql={n_soql}")

            if trial_connector is not None:
                trial_connector.close()

        # ── Phase 2: cluster by canonical answer ──
        # DAIL-SQL post_process.py:get_sqls analog: cluster trajectories by their
        # canonical answer (Evaluator.parse_answers output). Trajectories with no
        # usable answer are discarded (analog: SQLs whose execute flag is
        # 'exception' don't get a vote).
        clusters = collections.defaultdict(list)
        discarded = []
        for tr in trials:
            parsed = tr["final_answer"]
            if not parsed or parsed == ["None"]:
                discarded.append(tr)
                continue
            key = tuple(sorted(parsed))
            clusters[key].append(tr)

        # ── Phase 3: pick winner (largest cluster) ──
        # DAIL-SQL: cluster_sql_list.sort(key=lambda x: len(x), reverse=True);
        #           return cluster_sql_list[0][0]
        sorted_clusters = sorted(clusters.items(), key=lambda kv: -len(kv[1]))

        if not sorted_clusters:
            winning_key = None
            sc_reward = 0
        else:
            winning_key, _ = sorted_clusters[0]
            sc_reward = 1 if list(winning_key) == sorted(gt) else 0

        # Decision 6.5=A: identify winning trial as the lowest-trial-index
        # member of the winning cluster. branch_name is captured for the
        # saved JSON even though the branch itself gets dropped in cleanup
        # (decision 6.2=C).
        if winning_key is not None:
            winning_cluster_trials = clusters[winning_key]
            winning_trial_info = min(winning_cluster_trials, key=lambda tr: tr["trial"])
        else:
            winning_trial_info = None

        # ── Report ──
        single_acc = sum(tr["single_reward"] for tr in trials) / len(trials)
        total_cost = sum((tr["total_cost"] or 0) for tr in trials)

        print(f"\n=== Self-consistency results ===")
        print(f"  Per-trial summary:")
        for tr in trials:
            marker = "OK" if tr["single_reward"] == 1 else "  "
            ans_str = str(tr["final_answer"])
            branch_tag = f"  [{tr.get('branch_name')}]" if tr.get("branch_name") else ""
            print(f"    trial {tr['trial']:>2}: {ans_str:<32} "
                  f"reward={tr['single_reward']}  num_soql={tr['num_soql']:>2}  {marker}{branch_tag}")

        print(f"\n  Cluster distribution (largest first):")
        for key, cluster in sorted_clusters:
            print(f"    {list(key)}: {len(cluster)} trial(s)")
        if discarded:
            print(f"    [discarded - no usable answer]: {len(discarded)} trial(s)")

        print(f"\n  Ground truth:            {gt}")
        print(f"  Winning answer:          {list(winning_key) if winning_key else None}")
        if winning_trial_info is not None:
            print(f"  Winning trial:           "
                  f"#{winning_trial_info['trial']} "
                  f"(branch: {winning_trial_info.get('branch_name')})")
        print(f"  Single-trial accuracy:   "
              f"{single_acc:.1%} ({sum(tr['single_reward'] for tr in trials)}/{len(trials)})")
        print(f"  Self-consistency reward: {sc_reward}  "
              f"{'OK' if sc_reward == 1 else 'FAIL'}")
        print(f"  Lift over single-trial:  {sc_reward - single_acc:+.3f}")
        print(f"  Total cost:              ${total_cost:.4f}")
        print(f"  Total LLM calls:         {len(_llm_call_log)} "
              f"(across N={args.n} trials, ~{len(_llm_call_log) / args.n:.1f} per trial)")

        # ── Save ──
        if args.save:
            result = {
                "task_id":               target_idx,
                "task_type":             args.task,
                "gt_answer":             gt,
                "config": {
                    "n":             args.n,
                    "temperature":   args.temperature,
                    "model":         args.model,
                    "provider":      args.provider,
                    "org_type":      args.org_type,
                    "backend":       args.backend,
                    "max_turns":     args.max_turns,
                    "use_branching": use_branching,
                    "run_id":        run_id,
                },
                "trials":                trials,
                "clusters": {
                    str(list(key)): [tr["trial"] for tr in cluster]
                    for key, cluster in sorted_clusters
                },
                "discarded_trials":      [tr["trial"] for tr in discarded],
                "winning_answer":        list(winning_key) if winning_key else None,
                "winning_trial":         (winning_trial_info["trial"]
                                          if winning_trial_info is not None else None),
                "winning_branch":        (winning_trial_info.get("branch_name")
                                          if winning_trial_info is not None else None),
                "sc_reward":             sc_reward,
                "single_trial_accuracy": single_acc,
                "lift":                  sc_reward - single_acc,
                "total_cost":            total_cost,
                "total_llm_calls":       len(_llm_call_log),
            }
            out_dir = (
                pathlib.Path(__file__).resolve().parent.parent
                / "results" / "sc_runs"
            )
            out_dir.mkdir(parents=True, exist_ok=True)
            model_safe = args.model.replace("/", "_")
            out_path = out_dir / (
                f"{args.task}_{target_idx}_{model_safe}"
                f"_N{args.n}_T{args.temperature}.json"
            )
            out_path.write_text(json.dumps(result, indent=2, default=str))
            print(f"\nSaved to {out_path}")

        exit_code = 0 if sc_reward == 1 else 2

    finally:
        # Cleanup: drop ALL trial branches (decisions 6.2=C + 6.3=A + 6.4=B
        # in SELF_CONSISTENCY_DESIGN). The winning answer is already
        # recorded in the saved JSON; the branch itself is throwaway.
        if use_branching and master_connector is not None:
            if created_branches:
                print(f"\n=== Cleanup: dropping {len(created_branches)} trial branches ===")
                for branch in created_branches:
                    try:
                        master_connector.branch_destroy(branch)
                        print(f"  dropped '{branch}'")
                    except Exception as e:
                        print(f"  ERROR dropping '{branch}': {e}")
            # Defensive sweep: any sc_<run_id>_* still around (e.g.
            # branch_create succeeded but the bookkeeping list-append didn't
            # run because of an early exception)
            try:
                live_branches = master_connector.branch_list()
                prefix = f"sc_{run_id}_"
                orphans = [b for b in live_branches if b.startswith(prefix)]
                for orphan in orphans:
                    try:
                        master_connector.branch_destroy(orphan)
                        print(f"  dropped orphan '{orphan}'")
                    except Exception:
                        pass
            except Exception:
                pass
            master_connector.close()

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
