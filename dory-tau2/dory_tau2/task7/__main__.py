"""python -m dory_tau2.task7 run|report: see the package docstring."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m dory_tau2.task7", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run the workload with each method, then write the report")
    run.add_argument("--database-url", default=os.environ.get("DORY_TAU2_DATABASE_URL"),
                     help="a PostgreSQL database (default: $DORY_TAU2_DATABASE_URL)")
    run.add_argument("--template", default="tau2_airline", help="the schema with τ²'s airline tables")
    run.add_argument("--methods", nargs="+", default=None, help="default: dory-tau2 dory-dbos dory-langgraph")
    run.add_argument("--output", default=None, help="a new directory (default: results/task7-<time>)")
    run.add_argument("--workers", type=int, default=16)
    run.add_argument("--scripted-delay", type=float, default=10.0)
    run.add_argument("--reasoning-delay", type=float, default=10.0)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--dory-max-validations", type=int, default=None,
                     help="cap Dory's validates per task (default: validate while others commit)")
    run.add_argument("--max-step-deviations", type=int, default=None,
                     help="cap Dory's deviations of a step (default: progress tells nondeterminism)")
    run.add_argument("--deadline", type=float, default=1800.0)
    report = commands.add_parser("report", help="write comparison.md again from a run's files")
    report.add_argument("directory")
    args = parser.parse_args(argv)

    from loguru import logger

    logger.remove()  # τ²'s own logging: errors only, without the unknown cost of the scripted models
    logger.add(sys.stderr, level="ERROR", filter=lambda r: "isn't mapped yet" not in r["message"])
    from . import report as reporting

    if args.command == "report":
        print(reporting.write(Path(args.directory)))
        return 0
    if not args.database_url or not args.database_url.startswith("postgresql"):
        parser.error("the workload needs a PostgreSQL --database-url (or DORY_TAU2_DATABASE_URL)")
    import sqlalchemy as sa

    from .._store import Store
    from . import experiment, workload

    methods = args.methods or list(experiment.METHODS)
    for m in methods:
        experiment.method_of(m)  # unknown names fail before anything runs
    params = workload.Params(workers=args.workers, scripted_delay=args.scripted_delay,
                             reasoning_delay=args.reasoning_delay, seed=args.seed, deadline=args.deadline,
                             dory_max_validations=args.dory_max_validations,
                             max_step_deviations=args.max_step_deviations)
    output = Path(args.output or f"results/task7-{time.strftime('%Y%m%dT%H%M%S')}")
    output.mkdir(parents=True, exist_ok=False)
    (output / "manifest.json").write_text(json.dumps(experiment.manifest(params, methods), indent=2) + "\n")
    engine = sa.create_engine(args.database_url)
    try:
        if not sa.inspect(engine).has_table("flight_dates", schema=args.template):
            Store(args.database_url, template=args.template).setup()
    finally:
        engine.dispose()
    failed = False
    for m in methods:
        data = experiment.run_method(m, params, args.database_url, args.template, output)
        e = data["evaluation"]
        done = sum(r["outcome"] == "committed" for r in data["records"])
        print(f"{m}: {done}/{len(data['records'])} committed in {data['window_seconds']:.1f} s, "
              f"checks {'pass' if e['concurrency_checks_pass'] else 'FAIL'}, "
              f"foreground goals {'met' if e['foreground_database_goals'] else 'NOT met'}", flush=True)
        failed |= not e["concurrency_checks_pass"]
        reporting.write(output)
    print(output / "comparison.md")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
