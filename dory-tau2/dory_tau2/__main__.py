"""python -m dory_tau2: τ²-bench on Dory from the command line.

    setup   write τ²'s airline database into the template
    run     τ²'s own `tau2 run ...`, every simulation a Dory workflow
    oracle  every airline task with the oracle model, without Dory and on
            Dory, then the report of both (no real model needed)
    report  rewards, pass^k and what Dory did, for a run and its baseline

The business database is --database-url, or DORY_TAU2_DATABASE_URL:
postgresql+psycopg://USER:PASSWORD@HOST:PORT/DB, or sqlite:///FILE to try
things out. Results go where τ² puts them (data/simulations/<save-to>/).
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from ._store import SHARED, SIMULATION, Store


def main(argv: Optional[list[str]] = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="python -m dory_tau2", allow_abbrev=False, description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    def database(p: argparse.ArgumentParser, default: Optional[str] = None) -> None:
        p.add_argument("--database-url", default=os.environ.get("DORY_TAU2_DATABASE_URL", default),
                       help="the business database (default: $DORY_TAU2_DATABASE_URL)")
        p.add_argument("--template", default="tau2_airline",
                       help="the template schema on PostgreSQL (default: tau2_airline)")

    setup = commands.add_parser("setup", help="write τ²'s airline database into the template")
    database(setup)

    run = commands.add_parser("run", allow_abbrev=False, help="tau2 run ARGS..., on Dory",
                              description="Every other argument goes to `tau2 run`.")
    database(run)
    store_options(run)

    oracle = commands.add_parser("oracle", help="every airline task with the oracle model, plain and on Dory")
    database(oracle, default=None)
    oracle.add_argument("--task-ids", nargs="*", help="the tasks (default: all 50)")
    oracle.add_argument("--num-trials", type=int, default=1)
    oracle.add_argument("--max-concurrency", type=int, default=4)
    oracle.add_argument("--save-to", default=None, help="prefix of the two runs' names")

    report = commands.add_parser("report", help="rewards, pass^k and what Dory did")
    report.add_argument("results", help="a results.json, or a run name under τ²'s data/simulations")
    report.add_argument("--baseline", help="the same for the run without Dory")

    args, rest = parser.parse_known_args(argv)
    if args.command != "run" and rest:
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    if args.command == "setup":
        _store(args, parser).setup()
        print(f"τ²'s airline database is in {args.template if not args.database_url.startswith('sqlite') else args.database_url}")
    elif args.command == "run":
        _run(args, rest, parser)
    elif args.command == "oracle":
        _oracle(args)
    else:
        print_report(load_results(args.results), load_results(args.baseline) if args.baseline else None)


def store_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--isolation", choices=[SIMULATION, SHARED], default=SIMULATION,
                   help="a copy of the database per simulation (default), or all on the template")
    p.add_argument("--keep", action="store_true", help="keep each simulation's copy afterwards")
    p.add_argument("--verify", action="store_true",
                   help="compare each simulation's tables with τ²'s in-memory database")


def _store(args: argparse.Namespace, parser: argparse.ArgumentParser, **options: Any) -> Store:
    if not args.database_url:
        parser.error("no business database: give --database-url or set DORY_TAU2_DATABASE_URL")
    return Store(args.database_url, template=args.template, **options)


def _run(args: argparse.Namespace, rest: list[str], parser: argparse.ArgumentParser) -> None:
    if any(a == "--workers" or a.startswith("--workers=") for a in rest):
        parser.error("--workers runs simulations in other processes, without Dory")
    from tau2 import cli

    from ._adapter import install, uninstall

    store = _store(args, parser, isolation=args.isolation, keep=args.keep)
    install(store, verify=args.verify)
    try:
        sys.argv = ["tau2", "run", *rest]
        cli.main()
    finally:
        uninstall()
        store.close()


def _oracle(args: argparse.Namespace) -> None:
    """Both runs on the oracle model; no real model is called."""
    import dory
    from tau2.data_model.semantic_communication import CommunicateScoring
    from tau2.data_model.simulation import TextRunConfig
    from tau2.domains.airline.environment import get_tasks
    from tau2.runner.batch import run_domain

    from ._adapter import install, uninstall
    from .oracle import Oracle

    prefix = args.save_to or f"dory-oracle-{time.strftime('%Y%m%d-%H%M%S')}"
    scratch = None
    url = args.database_url
    if not url:
        scratch = tempfile.TemporaryDirectory(prefix="dory-tau2-")
        url = f"sqlite:///{Path(scratch.name) / 'airline.sqlite'}"
    with dory.FakeLLMServer(Oracle(get_tasks(None)), latency_seconds=(0.0, 0.0)) as server:
        llm = {"api_base": server.base_url, "api_key": "fake"}

        def config(name: str) -> TextRunConfig:
            return TextRunConfig(
                domain="airline", agent="llm_agent", llm_agent="openai/oracle-agent", llm_args_agent=llm,
                user="user_simulator", llm_user="openai/oracle-user", llm_args_user=llm,
                communicate_scoring=CommunicateScoring(scorer="substring"), task_ids=args.task_ids,
                num_trials=args.num_trials, max_concurrency=args.max_concurrency, save_to=name,
            )

        plain = run_domain(config(f"{prefix}-tau2"))
        store = Store(url, template=args.template)
        store.setup()
        install(store, verify=True)
        try:
            ours = run_domain(config(f"{prefix}-dory"))
        finally:
            uninstall()
            store.close()
            if scratch is not None:
                scratch.cleanup()
    print_report(ours, plain)


# --- the report ----------------------------------------------------------------------


def load_results(name: str) -> Any:
    from tau2.data_model.simulation import Results
    from tau2.utils.utils import DATA_DIR

    path = Path(name)
    if not path.exists():
        path = DATA_DIR / "simulations" / name / "results.json"
    return Results.load(path)


def _model_calls(sim: Any) -> int:
    """The model calls a simulation without Dory made: one per agent or user
    message, but the agent's greeting."""
    return max(0, sum(1 for m in sim.messages or [] if m.role in ("assistant", "user")) - 1)


def summary(results: Any) -> dict[str, Any]:
    from tau2.metrics.agent_metrics import compute_metrics

    metrics = compute_metrics(results)
    dory_runs = [s.info["dory"] for s in results.simulations if s.info and "dory" in s.info]
    out: dict[str, Any] = {
        "simulations": metrics.total_simulations,
        "avg_reward": round(metrics.avg_reward, 4),
        "pass_hat_k": {k: round(v, 4) for k, v in metrics.pass_hat_ks.items()},
        "infra_errors": metrics.infra_error_count,
        "model_calls": sum(_model_calls(s) for s in results.simulations),
    }
    if dory_runs:
        out["model_calls"] = sum(sum(d["model_calls"].values()) for d in dory_runs)
        for key in ("attempts", "validates", "repairs", "deviations", "claimed_steps",
                    "reused_model_calls", "function_runs", "tool_runs"):
            out[key] = sum(d.get(key, 0) for d in dory_runs)
        checked = [d["tables_match_tau2"] for d in dory_runs if "tables_match_tau2" in d]
        if checked:
            out["tables_match_tau2"] = f"{sum(checked)}/{len(checked)}"
    return out


def print_report(results: Any, baseline: Optional[Any] = None) -> None:
    ours = summary(results)
    rows = [("", "this run") + (("baseline",) if baseline is not None else ())]
    theirs = summary(baseline) if baseline is not None else {}
    for key in ours:
        rows.append((key, str(ours[key])) + ((str(theirs.get(key, "")),) if baseline is not None else ()))
    width = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for row in rows:
        print("  ".join(cell.ljust(w) for cell, w in zip(row, width)))
    if baseline is not None:
        mine = _rewards(results)
        base = _rewards(baseline)
        differ = sorted(t for t in mine.keys() | base.keys() if mine.get(t) != base.get(t))
        print(f"tasks whose rewards differ: {', '.join(differ) if differ else 'none'}")


def _rewards(results: Any) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for s in sorted(results.simulations, key=lambda s: (s.task_id, s.trial or 0)):
        reward = s.reward_info.reward if s.reward_info is not None else None
        out.setdefault(s.task_id, []).append(reward)
    return out


if __name__ == "__main__":
    main()
