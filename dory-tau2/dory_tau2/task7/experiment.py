"""One run of the workload per method, each on a fresh copy of the airline
tables, released as the reference releases it: every workflow waits at one
barrier, then after its seeded arrival jitter starts at once."""

from __future__ import annotations

import json
import random
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import dory
import sqlalchemy as sa

from .. import airline
from . import trace, workload
from .context import Run
from .evaluation import evaluate

METHODS = ("dory-tau2", "dory-dbos", "dory-langgraph")
TAU2_REVISION = "0c69df456a96aa76a1162591574dad9c427a34d7"


def method_of(name: str) -> Any:
    if name == "dory-tau2":
        from .core import CoreMethod

        return CoreMethod()
    if name == "dory-dbos":
        from .dbos_app import DbosMethod

        return DbosMethod()
    if name == "dory-langgraph":
        from .langgraph_app import LangGraphMethod

        return LangGraphMethod()
    raise ValueError(f"unknown method {name!r}; known: {', '.join(METHODS)}")


def run_method(name: str, params: workload.Params, database_url: str, template: str, output: Path) -> dict[str, Any]:
    """Run the workload with one method and write <output>/<name>.json."""
    run_id = uuid.uuid4().hex[:8]
    namespace = f"t7_{name.replace('-', '_')}_{run_id}"
    engine = sa.create_engine(database_url)
    run = Run(method=name, run_id=run_id, params=params, database_url=database_url,
              namespace=namespace, tables=airline.tables(namespace), tenant=f"t7-{run_id}", llm_base_url="")
    with engine.begin() as conn:
        airline.copy_tables(conn, airline.tables(template), run.tables)
        version = conn.execute(sa.text("SHOW server_version")).scalar_one()
    method = method_of(name)
    calls = workload.Calls()
    server = dory.FakeLLMServer(workload.ScriptedModel(params.scripted_delay), latency_seconds=(0.0, 0.0))
    with workload.recording(calls), server, trace.capturing() as events:
        run.llm_base_url = server.base_url
        method.start(run)
        try:
            results = _release(run, method)
        finally:
            method.stop()
    records = [_record(method, r, events, calls) for r in results]
    evaluation = evaluate(run, method, records, engine, template)
    engine.dispose()
    data = {
        "method": name, "run_id": run_id, "namespace": namespace, "tenant": run.tenant,
        "params": params.asdict(), "database": f"PostgreSQL {version}",
        "window_seconds": max(r["finished_at_seconds"] for r in records),
        "records": records, "evaluation": evaluation,
    }
    (output / f"{name}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n")
    return data


def _release(run: Run, method: Any) -> list[dict[str, Any]]:
    p = run.params
    ids = workload.workflow_ids(p)
    barrier = threading.Barrier(len(ids) + 1)
    arrivals = [random.Random(p.seed * 1000 + i).uniform(0, p.arrival_jitter) for i in range(len(ids))]
    released = [0.0]

    def worker(index: int) -> dict[str, Any]:
        workflow_id = ids[index]
        barrier.wait()
        time.sleep(arrivals[index])
        start = time.monotonic()
        outcome, error, output = "committed", None, None
        try:
            if workflow_id == workload.FOREGROUND:
                with airline.observe(run.audits):
                    output = method.foreground(run)
            else:
                output = method.background(run, index)
        except Exception as exc:  # the workflow failed: DoryError, ...
            outcome, error = "giveup", f"{type(exc).__name__}: {exc}"
        finished = time.monotonic()
        return {"workflow_id": workflow_id, "arrival_seconds": arrivals[index],
                "elapsed_seconds": finished - start, "finished_at_seconds": finished - released[0],
                "outcome": outcome, "error": error, "output": output}

    with ThreadPoolExecutor(max_workers=len(ids)) as pool:
        futures = [pool.submit(worker, i) for i in range(len(ids))]
        released[0] = time.monotonic()
        barrier.wait()
        return [f.result() for f in futures]


def _record(method: Any, result: dict[str, Any], events: trace.DoryEvents, calls: workload.Calls) -> dict[str, Any]:
    workflow_id = result["workflow_id"]
    m = trace.dory_metrics(events.of(method.dory_id(workflow_id)), method.is_compute)
    made = calls.of(workflow_id)
    actors = Counter(e["actor"] for e in made)
    return {
        "workflow_id": workflow_id,
        "task_type": workload.task_type(workflow_id),
        "outcome": result["outcome"],
        "error": result["error"],
        "arrival_seconds": result["arrival_seconds"],
        "elapsed_seconds": result["elapsed_seconds"],
        "finished_at_seconds": result["finished_at_seconds"],
        **{k: m.get(k, 0) for k in ("attempts", "db_conflicts", "deviation_rollbacks", "other_aborts",
                                     "repairs", "reuses")},
        "transactions": m.get("transactions", []),
        "preparation_seconds": m.get("preparation_seconds"),
        "repair_seconds": m.get("repair_seconds"),
        "backoff_seconds": m.get("backoff_seconds"),
        "new_agent_calls": actors["agent"],
        "new_user_calls": actors["user"],
        "new_background_calls": actors["background"],
        "call_seconds": sum(e["seconds"] for e in made),
        "output": result["output"],
    }


def manifest(params: workload.Params, methods: list[str]) -> dict[str, Any]:
    task = workload.task7()
    return {
        "workload": "task-7 contention: one scripted foreground conversation, background workflows "
                    "with two stable-fact reasoning stages and a hot price/baggage increment",
        "reference": "branch hack-result, tau-bench/aod-results/postgres-onepair-10s-20261002T135345Z",
        "params": params.asdict(), "methods": methods, "total_workflows": params.workers + 1,
        "tau2_revision": TAU2_REVISION,
        "task_sha256": __import__("hashlib").sha256(task.model_dump_json().encode()).hexdigest(),
    }
