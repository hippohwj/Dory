"""
The checks around one point of task8-hybrid-real-gpt-4o-dl100-run.sh.

before: the method's model calls made so far (the output's model_calls.jsonl,
HTTP retries included, plus --spent) and the most the next point can add must
stay within --cap; the cap is the method's, other methods' calls in the same
output do not count. after: the point's run must be there and valid, with at
most --agent-errors requests ended by a disagreeing answer and at most
--retried-share of its calls retried; the cap is checked again. Prints one
line; exit 1 means stop.
"""

import argparse
import json
import sys
from pathlib import Path


def lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("when", choices=("before", "after"))
    parser.add_argument("out", type=Path)
    parser.add_argument("method")
    parser.add_argument("policy")
    parser.add_argument("--cap", type=int, required=True)
    parser.add_argument("--spent", type=int, default=0)
    parser.add_argument("--per-request", type=int, default=100, help="the most calls one request can make")
    parser.add_argument("--requests", type=int, default=48)
    parser.add_argument("--agent-errors", type=int, default=2)
    parser.add_argument("--retried-share", type=float, default=0.05)
    args = parser.parse_args()

    calls = lines(args.out / "model_calls.jsonl")
    made = args.spent + sum(1 + (c.get("retries") or 0) for c in calls if c["method"] == args.method)
    if args.when == "before":
        most = args.requests * args.per_request
        ok = made + most <= args.cap
        print(f"  before {args.policy}: {made} calls so far, at most {most} more, cap {args.cap}: {'go' if ok else 'STOP'}")
        sys.exit(0 if ok else 1)

    runs = [r for r in lines(args.out / "runs.jsonl") if r["method"] == args.method and r["policy"] == args.policy]
    if not runs:
        print(f"  after {args.policy}: no run of {args.method} in {args.out}: STOP")
        sys.exit(1)
    run = runs[-1]
    mine = [c for c in calls if c["run_id"] == run["run_id"] and c["method"] == args.method]
    retried = sum(1 for c in mine if c.get("retries"))
    errors = run["outcomes"].get("agent_error", 0)
    problems = []
    if not run["valid"]:
        problems.append(f"invalid ({'; '.join(run['problems'])})")
    if errors > args.agent_errors:
        problems.append(f"{errors} agent errors")
    if mine and retried / len(mine) > args.retried_share:
        problems.append(f"{retried} of {len(mine)} calls retried")
    if made > args.cap:
        problems.append(f"{made} calls, over the cap {args.cap}")
    oltp = run.get("b_oltp_summary") or {}
    print(
        f"  after {args.policy}: {run['run_id']} valid={run['valid']} outcomes={run['outcomes']} "
        f"batch={run.get('batch_seconds')} calls={len(mine)} retried={retried} "
        f"b_oltp={oltp.get('committed')} total calls {made}: {'ok' if not problems else 'STOP: ' + ', '.join(problems)}"
    )
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
