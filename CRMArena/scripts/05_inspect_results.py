#!/usr/bin/env python3
"""Step 5 of TUTORIAL.md — print success rate + sample trajectories from a results dir or JSON file."""
import argparse
import glob
import json
import os
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("path", help="A results JSON file, or a directory containing results_*.json")
parser.add_argument("--samples", type=int, default=3, help="Number of sample rows to show per file")
args = parser.parse_args()

if os.path.isfile(args.path):
    files = [args.path]
elif os.path.isdir(args.path):
    files = sorted(glob.glob(os.path.join(args.path, "**", "results_*.json"), recursive=True))
    if not files:
        files = sorted(glob.glob(os.path.join(args.path, "results_*.json")))
else:
    sys.exit(f"No file or directory at {args.path!r}")

if not files:
    sys.exit(f"No results_*.json found under {args.path!r}")

grand_total = 0
grand_success = 0

for path in files:
    try:
        with open(path) as f:
            data = json.load(f)
    except Exception as e:
        print(f"\n=== {path} ===")
        print(f"  failed to read: {e}")
        continue

    print(f"\n=== {path} ===")
    if not data:
        print("  (empty — no tasks completed yet)")
        continue

    n = len(data)
    successes = sum(1 for d in data if d.get("reward") == 1)
    grand_total += n
    grand_success += successes
    print(f"  tasks: {n:>3}    success: {successes}/{n} ({successes / n:.1%})")

    print("  sample:")
    for d in data[: args.samples]:
        end_reason = (d.get("agent_info") or {}).get("end_reason") or {}
        snippet = str(end_reason.get("content", ""))[:80].replace("\n", " ")
        gt = d.get("gt_answer")
        print(
            f"    id={d.get('task_id'):>3}  reward={d.get('reward')}  "
            f"gt={gt}  ->  {snippet}"
        )

if len(files) > 1 and grand_total:
    print(
        f"\n--- overall: {grand_success}/{grand_total} "
        f"({grand_success / grand_total:.1%}) across {len(files)} file(s) ---"
    )
