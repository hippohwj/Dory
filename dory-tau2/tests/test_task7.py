"""The task-7 contention experiment (dory_tau2.task7): the scripted model plays
the reference's conversation, Dory's events become the reference's metrics,
and on PostgreSQL the three Dory methods run a small version of the
workload, commit every workflow, pass the correctness checks and get a report.

The PostgreSQL test needs dory-dbos and dory-langgraph importable too:
PYTHONPATH=$PWD/../dory-dbos:$PWD:$PWD/../dory-langgraph (the vendored dbos first).
"""

from __future__ import annotations

from pathlib import Path

import dory
import pytest

from dory_tau2.task7 import trace, workload


def request(model: str, roles: list[str]) -> dory.ChatRequest:
    messages = tuple({"role": r, "content": "x"} for r in roles)
    return dory.ChatRequest(model=model, messages=messages, body={})


def test_the_scripted_model_plays_the_reference_conversation() -> None:
    user = [workload.scripted_reply(request(workload.USER_MODEL, ["system"] + ["assistant"] * n)) for n in range(3)]
    assert user == list(workload.USER_LINES) and user[-1] == workload.STOP
    steps = [workload.scripted_reply(request(workload.AGENT_MODEL, ["system"] + ["assistant"] * n))
             for n in range(1, 9)]
    names = [s.tool_calls[0].name if isinstance(s, dory.ChatReply) else "text" for s in steps]
    assert names == ["get_user_details", "get_reservation_details", "get_reservation_details", "text",
                     "update_reservation_flights", "cancel_reservation", "cancel_reservation", "text"]
    assert steps[0].tool_calls[0].id == "script-1"


def test_dory_events_become_the_reference_metrics() -> None:
    events = [
        (0.0, "taken by execution e1"),
        (0.0, "a1 PREPARE run the function"),
        (0.0, "a1 PREPARE execute 0:reason_flight"),
        (20.0, "a1 PREPARE memo complete"),
        (20.0, "a1 VALIDATE begin V"),
        (20.1, "a1 VALIDATE take recorded output 1:reason_flight"),
        (20.2, "a1 VALIDATE deviation 4:read_counter: result changed"),
        (20.2, "a1 VALIDATE deviation at step 4: roll back V"),
        (20.2, "a1 REPAIR run the function, deviations at steps 4"),
        (20.2, "a1 REPAIR claim 1:reason_flight: not affected"),
        (20.2, "a1 REPAIR claim 2:read_reservation: not affected"),
        (20.5, "a1 REPAIR memo complete"),
        (20.5, "a1 VALIDATE begin V"),
        (20.6, "a1 VALIDATE 40001: validate again in 0.05s"),
        (20.7, "a1 VALIDATE begin V"),
        (20.7, "a1 VALIDATE take recorded output 1:reason_flight"),
        (20.8, "a1 VALIDATE commit"),
        (20.9, "committed SUCCESS in attempt 1"),
    ]
    m = trace.dory_metrics(events, lambda name: name.startswith("reason"))
    assert (m["attempts"], m["db_conflicts"], m["deviation_rollbacks"], m["repairs"]) == (3, 1, 1, 1)
    assert m["reuses"] == 3  # taken twice in V, claimed once in repair; read_reservation is a db step
    assert [t["outcome"] for t in m["transactions"]] == ["deviation", "conflict", "commit"]
    assert m["preparation_seconds"] == pytest.approx(20.0)
    assert m["repair_seconds"] == pytest.approx(0.3)
    assert m["backoff_seconds"] == pytest.approx(0.05)
    assert sum(t["seconds"] for t in m["transactions"]) == pytest.approx(0.2 + 0.1 + 0.2)


def test_all_methods_run_the_workload(pg_url: str, pg_schema: str, tmp_path: Path) -> None:
    pytest.importorskip("dory_langgraph")
    dbos = pytest.importorskip("dbos")
    if not hasattr(dbos, "_dory_adapter") and not (Path(dbos.__file__).parent / "_dory_adapter.py").exists():
        pytest.skip("the dbos package is not dory-dbos")
    from dory_tau2._store import Store
    from dory_tau2.task7 import experiment, report

    Store(pg_url, template=pg_schema).setup()
    params = workload.Params(workers=4, scripted_delay=0.05, reasoning_delay=0.05)
    methods = list(experiment.METHODS)
    (tmp_path / "manifest.json").write_text(__import__("json").dumps(experiment.manifest(params, methods)))
    import sqlalchemy as sa

    engine = sa.create_engine(pg_url)
    try:
        for name in methods:
            data = experiment.run_method(name, params, pg_url, pg_schema, tmp_path)
            assert all(r["outcome"] == "committed" for r in data["records"]), (name, data["records"])
            e = data["evaluation"]
            assert e["concurrency_checks_pass"] and e["foreground_database_goals"], (name, e)
            assert e["tool_replay_count"] == 6
            foreground = next(r for r in data["records"] if r["workflow_id"] == workload.FOREGROUND)
            assert foreground["new_agent_calls"] >= 8 and foreground["new_user_calls"] >= 3
            assert foreground["attempts"] >= 1 and foreground["preparation_seconds"] > 0
            with engine.begin() as conn:  # the run's copy of the tables goes with the test's schema
                conn.execute(sa.text(f'ALTER SCHEMA "{data["namespace"]}" RENAME TO "{pg_schema}_{name.replace("-", "_")}"'))
    finally:
        engine.dispose()
    text = report.write(tmp_path).read_text()
    for label in ("dory-tau2", "dory-dbos", "dory-langgraph"):
        assert f"| {label} | Foreground |" in text
    assert (tmp_path / "figures" / "03_aborted_transaction_time.png").exists()
