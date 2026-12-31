"""
Figure 8's ablation on the OpenAI Agents SDK (task8_openai_agents_ablation, its
launcher, its runner, its run script and its figure), without a database:

- the lines and Dory's settings each gives; the place of the search at each a;
  the instructions (the search after the first reservations, the route and the
  date only, the handle's number); install() and uninstall();
- a request at every a run by the SDK's Runner on canned tools and the fake
  model: 11 calls in the order of the stages, the search without a flight
  number, the booking and the reply of the family; the same for dory-c2a's and
  dory-c2's calls, answered call by call;
- the commit probe's summary, the check of a plain-tools reply, the events'
  patterns on Dory's lines;
- the runner: the 67 runs and their order, a run's checks, a stalled run made
  again and the run the summary uses, --resume, the summary's files and the
  figure drawn from them (the method process replaced by made-up results).

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_openai_agents_ablation.py
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import logging
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_agents_test")

import pytest

pytest.importorskip("agents", reason="needs openai-agents")
pytest.importorskip("dory_openai_agents", reason="needs dory-openai-agents")

from premise_bench import task8_common as t8
from premise_bench import task8_compare as compare
from premise_bench import task8_history as hist
from premise_bench import task8_openai_agents as agents
from premise_bench import task8_openai_agents_ablation as ab
from premise_bench import task8_openai_agents_ablation_compare as rc
from premise_bench import task8_openai_agents_history as family

TAU_BENCH = Path(__file__).resolve().parents[1]
CALIBRATION = TAU_BENCH / "results" / "eval-calibration-gpt-4o" / "history-from-task8.json"

_spec = importlib.util.spec_from_file_location(
    "history_tests", Path(__file__).with_name("test_task8_openai_agents_history.py")
)
canned = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(canned)  # its canned tools and the program run on them


@pytest.fixture(autouse=True)
def nothing_installed():
    yield
    ab.uninstall()
    if family._installed["history"] is not None:
        family.uninstall()


# ============================================================
# The lines and the search's place
# ============================================================

def test_the_lines_are_the_bars():
    assert list(ab.LINES) == ["ssi", "base", "repair", "reduction", "full"]
    assert [(x.variant, x.early_validation, x.repair_mode) for x in ab.LINES.values()] == [
        ("long-ssi", None, None), ("dory", "off", "selective_reuse"), ("dory", "repair", "selective_reuse"),
        ("dory-c2", "off", "selective_reuse"), ("dory-c2", "repair", "selective_reuse"),
    ]
    assert ab.LINES["ssi"].dory_settings() == {}
    assert list(ab.OTHERS) == ["pushdown", "early", "prefix"]
    assert ab.OTHERS["prefix"].dory_settings() == {"repair_mode": "prefix", "early_validation": "off"}


def test_the_configuration_comes_from_the_environment():
    given = {"TASK8_SDK_ABLATION": '{"position": 8, "line": "early"}'}
    assert ab.configuration_from_env(given) == ab.Configuration(8, "early")
    for bad in ({}, {"TASK8_SDK_ABLATION": "[]"}, {"TASK8_SDK_ABLATION": '{"position": 8}'},
                {"TASK8_SDK_ABLATION": '{"position": 3, "line": "early"}'},
                {"TASK8_SDK_ABLATION": '{"position": 8, "line": "C2"}'},
                {"TASK8_SDK_ABLATION": '{"position": 8, "line": "base", "arrivals_per_min": 0}'},
                {"TASK8_SDK_ABLATION": '{"position": 8, "line": "base", "rate": 4}'}):
        with pytest.raises(ValueError):
            ab.configuration_from_env(bad)


@pytest.mark.parametrize("position,first", [(2, 7), (4, 5), (6, 3), (8, 1)])
def test_the_calls_after_the_search(position, first):
    stages = ab.stages(position)
    assert ab.opened_first(position) == first
    assert len(stages) == 11 and set(stages) == set(family.stages(7))
    assert len(stages) - stages.index("search_params") - 1 == position  # a: the calls after the search's
    assert stages.index("search_params") == 1 + first  # sent the profile and the first reservations
    if position == 2:
        assert stages == family.stages(7)  # the family's own order


@pytest.mark.parametrize("position", ab.POSITIONS)
def test_the_instructions_put_the_search_where_it_is(position):
    first = ab.opened_first(position)
    texts = ab.instructions(position)
    for name, text in texts.items():
        steps = [line for line in text.splitlines() if line.startswith("3. ")]
        assert len(steps) == 1 and "3. Then search the direct flights of that route on the date" in steps[0]
        if first == 7:
            assert "open every reservation their profile lists" in text and "After the search open" not in text
        else:
            assert "open every reservation" not in text
            assert f"After the search open the other {7 - first} reservations, one a turn" in steps[0]
            assert (f"open the first {first} of the reservations" if first > 1 else "open the first of the reservations") in text
    # No line's search names a flight: what it asks for is the same at every a.
    assert "without a flight number" in texts["INSTRUCTIONS"] and "without a flight number" in texts["C2A_INSTRUCTIONS"]
    assert "flight_number null" in texts["C2_INSTRUCTIONS"]
    assert agents.C2_MARK in texts["C2_INSTRUCTIONS"] and agents.C2_MARK not in texts["C2A_INSTRUCTIONS"]
    assert set(re.findall(r"fare_(\d+)_HAT271", texts["C2_INSTRUCTIONS"])) == {str(first + 2)}
    digests = {ab.instructions_sha256(ab.Configuration(position, line)) for line in ab.ALL_LINES}
    assert len(digests) == 3  # one for the plain tools, one for dory-c2a's, one for dory-c2's


def test_install_and_uninstall(monkeypatch):
    names = ("STAGES", "MAX_TURNS", "INSTRUCTIONS", "C2A_INSTRUCTIONS", "C2_INSTRUCTIONS", "fake_answer", "result_of")
    before = {name: getattr(agents, name) for name in names}
    common_before = {name: getattr(t8, name) for name in
                     ("DORY_EXTRA", "prepare_business_database", "run_workers", "business_check", "STAGES")}
    patterns = agents.AgentDoryEvents.PATTERNS

    config = ab.install(ab.Configuration(8, "early"))
    assert agents.STAGES == ab.stages(8) and agents.MAX_TURNS == 16
    settings = agents.dory_settings(300.0)
    assert (settings["repair_mode"], settings["early_validation"]) == ("selective_reuse", "repair")
    assert settings["skip_read_only"] is True
    with pytest.raises(RuntimeError):
        ab.install(config)
    with pytest.raises(ValueError):
        ab.run({}, "RUN", variant="dory-c2")  # early runs dory-c2a
    ab.uninstall()
    monkeypatch.setenv("TASK8_OBSERVING", "c2")
    with pytest.raises(ValueError, match="TASK8_OBSERVING"):
        ab.install(config)  # Long-SSI would have dory-c2's tools

    assert {name: getattr(agents, name) for name in names} == before
    assert {name: getattr(t8, name) for name in common_before} == common_before
    assert agents.AgentDoryEvents.PATTERNS is patterns and family._installed["history"] is None


# ============================================================
# A request, on canned tools
# ============================================================

@pytest.mark.parametrize("position", ab.POSITIONS)
def test_a_request_searches_after_the_first_reservations(position):
    data = canned.seen(7)
    first = ab.opened_first(position)
    ab.install(ab.Configuration(position, "base"))
    result, calls, sent = canned.run_canned(data)
    record = agents.result_of(data["req"], [item.to_input_item() for item in result.new_items], result.final_output)
    stages = [agents.STAGES[sum(1 for m in r.messages if m.get("role") == "tool")] for r in sent]
    ab.uninstall()

    opened = [("get_reservation_details", rid) for rid in data["user"]["reservations"]]
    assert calls == [
        ("get_user_details", data["req"]["customer_id"]),
        *opened[:first],
        ("search_direct_flight", (t8.ORIGIN, t8.DESTINATION, data["req"]["date"])),
        *opened[first:],
        ("book_reservation", [{"flight_number": t8.TARGET_FLIGHT, "date": data["req"]["date"]}]),
    ]
    assert stages == list(ab.stages(position)) and len(sent) == 11
    assert record["outcome"] == "booked" and record["search_seats"] == 400

    # The family's own order gives the same reply, which names the charge.
    family.install(7, {})
    expected, _, _ = canned.run_canned(data)
    family.uninstall()
    assert result.final_output == expected.final_output
    charge = 2 * t8.TARGET_PRICE
    booked = [{"request_id": "r", "reply": result.final_output}]
    assert ab.wrong_replies(booked, {"r": charge}) == []
    assert ab.wrong_replies(booked, {"r": charge + 1})[0]["wrong"] == ["reply"]
    assert ab.wrong_replies(booked, {})[0]["charge"] is None


@pytest.mark.parametrize("position", ab.POSITIONS)
@pytest.mark.parametrize("line", ["pushdown", "early", "reduction", "full"])
def test_the_calls_with_views_and_handles(position, line):
    data = canned.seen(7)
    first = ab.opened_first(position)
    ab.install(ab.Configuration(position, line))
    bound = line in ("reduction", "full")
    told = agents.C2_INSTRUCTIONS if bound else agents.C2A_INSTRUCTIONS
    handle = f"fare_{first + 2}_HAT271"
    messages: list[dict] = [{"role": "user", "content": agents.request_input(data["req"])}]
    made: list[tuple[str, Any]] = []
    for _ in range(12):
        answer = agents.fake_answer(canned.chat(told, messages))
        if isinstance(answer, str):
            made.append(("reply", answer))
            break
        call = answer.tool_calls[0]
        made.append((call.name, dict(call.arguments)))
        if call.name == "get_user_details":
            output: Any = data["user"]
        elif call.name == "get_reservation_details":
            output = data["reservations"][call.arguments["reservation_id"]]
        elif call.name == "search_direct_flight":
            read = {"seats_for_2": True, "seats_for_1": True}
            read.update({"two_fares_fit": True, "fare": {"$ref": handle}} if bound else {"price": t8.TARGET_PRICE})
            output = [{"flight_number": "HAT139", "seats_for_2": False, "seats_for_1": True},
                      {"flight_number": t8.TARGET_FLIGHT, **read}]
        else:
            output = {"booked": True}
        messages += [{"role": "assistant", "content": None}, {"role": "tool", "content": agents.dump(output)}]
    ab.uninstall()

    details = ["get_reservation_details"]
    assert [name for name, _ in made] == [
        "get_user_details", *details * first, "search_direct_flight", *details * (7 - first), "book_reservation", "reply",
    ]
    assert [args["reservation_id"] for name, args in made if name in details] == data["user"]["reservations"]
    search = made[first + 1][1]
    assert "flight_number" not in search and search["date"] == data["req"]["date"]
    assert [x["name"] for x in search["observe"]] == (
        ["seats_for_2", "seats_for_1", "two_fares_fit"] if bound else ["price", "seats_for_2", "seats_for_1"])
    assert ("bind" in search) == bound
    booking = made[-2][1]
    assert booking["flights"] == [{"flight_number": t8.TARGET_FLIGHT, "date": data["req"]["date"]}]
    amount = booking["payment_methods"][0]["amount"]
    assert amount == ({"$expr": f"{handle} * 2"} if bound else 2 * t8.TARGET_PRICE)
    if bound:
        assert f"{{{{{handle} * 2}}}}" in made[-1][1]
    else:
        assert agents.names_amount(made[-1][1], 2 * t8.TARGET_PRICE)


# ============================================================
# The commit probe and Dory's events
# ============================================================

def test_the_probe_s_summary():
    commits = [(None, 9.0), (0.2, 0.001), (0.7, 0.002), (1.2, 0.003), (1.7, 1.25)]
    summary = ab.probe_summary(commits)
    assert summary["commits"] == 4  # the one before the release is left out
    assert summary["max_seconds"] == 1.25 and summary["stalled_commits"] == 1 and summary["median_seconds"] == 0.003
    assert summary["slowest"][0] == {"start": 1.7, "seconds": 1.25}
    empty = ab.probe_summary([], error="OperationalError: gone")
    assert empty["max_seconds"] is None and empty["stalled_commits"] == 0 and empty["error"]


def test_dory_s_events_are_counted():
    lines = {
        "SPECULATE execute 1:model:fake-model": ("reasoning_runs", "reasoning_first_runs"),
        "REPAIR execute 5:model:fake-model": ("reasoning_runs", "reasoning_reruns"),
        "REPAIR claim 3:model:fake-model": ("reasoning_claimed",),
        "REPAIR reuse 5:model:fake-model: request unchanged": ("reasoning_reused",),
        "SPECULATE early check 6:get_reservation_details: 2 calls match": ("early_checks",),
        "SPECULATE early miss 4:search_direct_flight: recorded [], now []": ("early_misses",),
        "SPECULATE early repair: deviation at call 4": ("early_repairs",),
        "SPECULATE run outside V 4:search_direct_flight: []": ("db_outside_v",),
        "SPECULATE 40001 outside V, wait 150 ms 20:book_reservation": ("retries_outside_v",),
        "VALIDATE changed 4:search_direct_flight: recorded [], now []": (),
        "VALIDATE deviation at call 5: roll back V": ("deviations",),
        "VALIDATE commit": (),
    }
    ab.install(ab.Configuration(8, "early"))
    for text, names in lines.items():
        events = agents.AgentDoryEvents()
        events.emit(logging.LogRecord("dory", 10, "", 0, f"Dory wf {text}", (), None))
        counted = {name for name, n in events.of("wf").items() if n}
        assert counted == set(names), text


# ============================================================
# The runner
# ============================================================

def test_the_planned_runs():
    runs = rc.planned("eval-ablation")
    assert len(runs) == 60 and len(set(runs)) == 60
    assert {(r.line, r.position, r.seed) for r in runs} == {
        (line, a, seed) for line in ab.LINES for a in ab.POSITIONS for seed in rc.SEEDS}
    # The lines of a seed and an a run one after the other, backward on an odd seed.
    assert [r.line for r in runs[:5]] == ["ssi", "base", "repair", "reduction", "full"]
    second = [r for r in runs if r.seed == 1]
    assert [r.line for r in second[:5]] == ["full", "reduction", "repair", "base", "ssi"]
    assert [r.position for r in second] == [a for a in ab.POSITIONS for _ in range(5)]
    assert {r.condition for r in runs} == {rc.SWEEP}
    assert runs[1].key() == "w16-h0.9-d0-a2-base-fake"
    assert rc.SWEEP.b_oltp() is None and rc.SMOKE.b_oltp() is None
    # What a run's process is told is what the module reads, for the lines beside the figure too.
    others = rc.chosen_runs(arguments(Path("unused"), stage="eval-ablation", lines="pushdown,early,prefix"))
    assert len(others) == 36 and {r.line for r in others} == set(ab.OTHERS)
    for r in [*runs, *others]:
        assert ab.configuration_from_env(rc.run_environment({}, r)) == r.configuration()
        assert rc.METHODS[r.line] == (rc.LAUNCHER, ["--variant", ab.ALL_LINES[r.line].variant])
    smoke = rc.planned("eval-ablation-smoke")
    assert len(smoke) == 10 and {r.condition.workers for r in smoke} == {4}


def test_tasks_that_arrive_at_a_rate(monkeypatch):
    runs = rc.chosen_runs(arguments(Path("unused"), stage="eval-ablation", arrivals_per_min=4.0))
    assert len(runs) == 60 and {r.condition.arrivals_per_min for r in runs} == {4.0}
    assert runs[1].key() == "w16-h0.9-d0-o4-a2-base-fake" and runs[1].condition.b_oltp() is None
    config = ab.configuration_from_env(rc.run_environment({}, runs[1]))
    assert config == runs[1].configuration() and config.to_dict()["arrivals_per_min"] == 4.0
    assert "arrivals_per_min" not in ab.Configuration(2, "base").to_dict()  # the records made before stay valid

    asked = []

    class NoProbe:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def summary(self):
            return {}

    monkeypatch.setattr(ab, "CommitProbe", NoProbe)
    monkeypatch.setattr(ab.hybrid_ol, "open_workers", lambda *a, **k: asked.append(("open", a[2], a[3])) or {})
    monkeypatch.setitem(ab._installed, "saved", {t8: {"run_workers": lambda *a, **k: asked.append("in turn") or {}}})
    for config in (config, ab.Configuration(2, "base")):
        monkeypatch.setitem(ab._installed, "config", config)
        assert ab.run_workers({}, None, 300.0) == {"commit_probe": {}}
    monkeypatch.undo()
    assert asked == [("open", 4 / 60, 300.0), "in turn"]


def test_a_run_whose_tasks_arrive_is_checked_for_its_rate():
    run = rc.chosen_runs(arguments(Path("unused"), stage="eval-ablation", arrivals_per_min=4.0))[1]
    manifest = hist.make_manifest(7, 16, "hotspot:0.9", 0, 2)
    block = {"rate": 4 / 60, "requests": 32, "waited": 0}
    assert rc.configuration_problems(run, made_up(run, manifest, "c", hybrid_ol=block), "c") == []
    for wrong in ({}, {**block, "rate": 0.1}, {**block, "waited": 2}):
        assert len(rc.configuration_problems(run, made_up(run, manifest, "c", hybrid_ol=wrong), "c")) == 1


LLM = {"backend": "fake", "model": t8.FAKE_MODEL, "temperature": 0.0, "json_mode": True, "extra_body": {},
       "timeout": 120.0, "max_retries": 3}


def made_up(run: rc.Run, manifest: dict, calibration: str, latency: float = 30.0, slowest: float = 0.01,
            **changes: Any) -> dict:
    """A method's output that passes every check, its tasks taking latency seconds."""

    config = run.configuration()
    records = [{
        "request_id": req["request_id"], "task_number": req["task_number"], "outcome": "booked", "latency": latency + i,
        "pool_waits": {"seconds": 0.0, "count": 0}, "reasoning": {"confirm_booking": 11}, "tool_attempts": {},
        "tool_seconds": {}, "dory": {"validates": 1, "deviations": 0, "repairs": 0}, "model_cost": {"dollars": 0.01},
        "window": {"search_at": 1.0, "commit_at": 21.0, "seconds": 20.0, "search_missed": False},
        "trace": [{"kind": "reason", "stage": "confirm_booking", "start": 0.0, "seconds": 2.0}],
    } for i, req in enumerate(manifest["requests"])]
    oltp = run.condition.b_oltp()
    result = {
        "records": records, "history": 7, "manifest_sha256": manifest["sha256"],
        "llm": rc.expected_llm(LLM), "sampled": {"sha256": calibration},
        "system_database": {"missing": [], "unexpected": [], "found": 1, "expected": 1},
        "workflows": {r["request_id"]: "SUCCESS" for r in records}, "business_check": [], "consistency_check": [],
        "batch_seconds": 60.0, "pools": {}, "launch": {"dory_limits": config.settings.dory_settings()},
        "ablation": {**config.to_dict(), "instructions_sha256": ab.instructions_sha256(config)},
        "commit_probe": ab.probe_summary([(0.5, 0.004), (1.0, slowest)]),
    }
    if oltp:
        result["b_oltp"] = {
            "spec": {k: v for k, v in oltp.items() if k != "ratio"}, "seconds": 60.0, "transactions": 20, "failed": 0,
            "skipped": 0, "tpm": 20.0, "latency_ms": {"p90": 3.0}, "lock_wait_ms": {"mean": 0.1}, "hottest": None,
        }
        result["b_oltp_check"] = []
    result.update(changes)
    return result


def test_a_run_s_checks(tmp_path):
    run = rc.Run("early", 8, 0, rc.SMOKE)
    manifest = hist.make_manifest(7, 4, "hotspot:0.9", 0, 1)

    def line(of: rc.Run = run, **changes: Any) -> dict:
        ran = {"exit_code": 0, "process_seconds": 61.0, "result": made_up(of, manifest, "CAL", **changes)}
        return rc.run_line("eval-ablation-smoke", of, "RUN", manifest, ran, LLM, "CAL", tmp_path)

    good = line()
    assert good["valid"] and not good["stalled"], good["problems"]
    assert (good["method"], good["line"], good["position"], good["config"]) == (
        "early", "early", 8, "w4-h0.9-d0-a8-early-fake")
    assert line(slowest=0.8)["stalled"] and line(slowest=0.8)["valid"]
    # A task timed out is an outcome, a failed one is not.
    records = made_up(run, manifest, "CAL")["records"]
    records[0]["outcome"] = "timed_out"
    assert line(records=records)["valid"]
    records[0]["outcome"] = "failed"
    assert line(records=records)["problems"] == ["1 failed"]
    assert line(consistency_check=[{}])["problems"] == ["1 inconsistent bookings or replies"]
    assert line(launch={"dory_limits": {"repair_mode": "selective_reuse", "early_validation": "off"}})["problems"] == [
        "Dory ran with early_validation 'off', not 'repair'"]
    assert line(sampled={"sha256": "another"})["problems"] == ["the run's calibration is not the one asked for"]
    assert "is not" in line(ablation={})["problems"][0]
    assert line(commit_probe={"commits": 0, "error": "gone"})["problems"] == ["the commit probe: gone"]
    assert line(history=1)["problems"] == ["the run had history 1, not 7"]
    beside = rc.Run("early", 8, 0, rc.Condition(4, "hotspot:0.9", 1, 1.0, 45.0, "fine"))
    assert line(beside)["valid"] and "b_oltp" in line(beside, b_oltp=None)["problems"][0]

    # On one hot date the tasks' own bookings change what the others read. On private dates a deviation is a bug.
    records = made_up(run, manifest, "CAL")["records"]
    records[0]["dory"]["deviations"] = 2
    assert line(records=records)["valid"]
    calm = rc.Run("full", 8, 0, rc.Condition(4, "private", 1))
    assert line(calm)["valid"]
    records = made_up(calm, manifest, "CAL")["records"]
    records[0]["dory"]["deviations"] = 2
    assert line(calm, records=records)["problems"] == ["2 deviations though nothing the tasks read was written"]

    # Long-SSI: nothing of Dory's in its records, nor in what the run launched.
    ssi = rc.Run("ssi", 8, 0, rc.SMOKE)
    records = [{k: v for k, v in r.items() if k not in ("dory", "window")}
               for r in made_up(ssi, manifest, "CAL")["records"]]
    assert line(ssi, records=records, launch={})["valid"]
    assert ssi.key() == "w4-h0.9-d0-a8-ssi-fake"


def test_the_run_the_summary_uses():
    def made(key: str, name: str, slowest: float, valid: bool = True) -> dict:
        return {"config": key, "seed": 0, "run_id": name, "valid": valid, "stalled": slowest > ab.STALL_SECONDS,
                "commit_probe": {"max_seconds": slowest}}

    lines = [made("k", "a", 2.0), made("k", "b", 0.1), made("k", "c", 0.05)]
    assert not rc.finished(lines[:1], "k", 0) and rc.finished(lines[:2], "k", 0)
    assert [x["run_id"] for x in rc.used_runs(lines)] == ["b"]  # the first that did not stall
    stalled = [made("k", "a", 2.0), made("k", "b", 0.9), made("k", "c", 1.5)]
    assert not rc.finished(stalled[:2], "k", 0) and rc.finished(stalled, "k", 0)
    assert [x["run_id"] for x in rc.used_runs(stalled)] == ["b"]  # all stalled: the least
    invalid = [made("k", "a", 0.1, valid=False)]
    assert not rc.finished(invalid, "k", 0) and rc.used_runs(invalid) == []


@pytest.fixture
def replay_file(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """history-from-task8.json built anew from the recorded calls (the repository has the same), as CALIBRATION."""

    out = tmp_path_factory.mktemp("calibration")
    (out / "task8.calls.jsonl").write_bytes(CALIBRATION.with_name("task8.calls.jsonl").read_bytes())
    environ = {**os.environ, "PY": sys.executable, "OUT": str(out), "TPCC_OUT": str(out),
               "PYTHONPATH": os.pathsep.join([str(TAU_BENCH / "src"), os.environ.get("PYTHONPATH", "")])}
    environ.pop("TASK8_LLM_MODEL", None)
    script = TAU_BENCH.parent / "final-report" / "scripts" / "eval-calibration-run.sh"
    subprocess.run(["bash", str(script), "build-history-from-task8"], env=environ, check=True, capture_output=True)
    monkeypatch.setattr(sys.modules[__name__], "CALIBRATION", out / CALIBRATION.name)
    return out / CALIBRATION.name


@pytest.fixture
def without_processes(replay_file: Path, monkeypatch: pytest.MonkeyPatch):
    """The runner with task8_compare.run_method giving made-up results, and no database: what it was asked to run."""

    from premise_bench import sampled_model

    calibration = sampled_model.load(replay_file).sha256
    asked: list[str] = []
    slow: list[str] = []  # the configurations whose next run stalls
    broken: list[str] = []  # and those whose next run gives no output
    latency = {"ssi": 90.0, "base": 80.0, "repair": 60.0, "reduction": 40.0, "full": 25.0}

    def run_method(method, path, run_id, d, output, timeout, deadline, calls, env, spec):
        assert compare.METHODS is rc.METHODS and d == 0.0 and deadline == 300.0 and env["TASK8_LLM"] == "fake"
        assert os.environ["TASK8_SAMPLED_LATENCY"] == str(CALIBRATION)
        config = ab.configuration_from_env(env)
        assert config.line == method
        key = run_id.rsplit("-s", 1)[0]
        asked.append(re.sub(r"-\d{8}T\d{6}Z$", "", run_id))
        if key in broken:
            broken.remove(key)
            return {"exit_code": 1, "process_seconds": 1.0, "result": None}
        manifest = json.loads(Path(path).read_text())
        assert spec is None
        run = rc.Run(config.line, config.position, manifest["seed"], rc.SMOKE)
        slowest = 0.7 if key in slow else 0.01
        if key in slow:
            slow.remove(key)
        result = made_up(run, manifest, calibration, latency[method] + config.position, slowest)
        return {"exit_code": 0, "process_seconds": 61.0, "result": result}

    ids = iter(range(10**6))  # runs begin in the same second here: their IDs must differ all the same
    monkeypatch.setattr(compare, "new_run_id", lambda key, seed: f"{key}-s{seed}-20261221T{next(ids):06d}Z")
    monkeypatch.setattr(compare, "run_method", run_method)
    monkeypatch.setattr(t8, "build_template", lambda: False)
    monkeypatch.setattr(t8, "server_settings", lambda: {"max_connections": "400"})
    monkeypatch.setattr(t8, "versions", lambda: {})
    monkeypatch.setenv("TASK8_SAMPLED_LATENCY", "")
    return argparse.Namespace(asked=asked, slow=slow, broken=broken)


def arguments(output: Path, **given: Any) -> argparse.Namespace:
    return argparse.Namespace(**{
        "stage": "eval-ablation-smoke", "lines": None, "positions": None, "seeds": None, "deadline": 300.0,
        "arrivals_per_min": None, "sampled_latency": CALIBRATION, "output": output, "resume": False, **given,
    })


def jsonl(path: Path) -> list[dict]:
    return [json.loads(text) for text in path.read_text().splitlines()]


def test_a_stage_from_the_first_run_to_the_summary(tmp_path, without_processes, capsys):
    out = tmp_path / "set"
    stalled = "w4-h0.9-d0-a2-reduction-fake"
    without_processes.slow.append(stalled)
    without_processes.broken.append("w4-h0.9-d0-a8-reduction-fake")
    with pytest.raises(SystemExit, match="stopped: w4-h0.9-d0-a8-reduction-fake seed 0: no output"):
        rc.run(arguments(out))
    asked = list(without_processes.asked)
    assert asked.count(f"{stalled}-s0") == 2 and len(asked) == 10  # one made again, stopped at the ninth
    with pytest.raises(SystemExit, match="holds runs"):
        rc.run(arguments(out))
    with pytest.raises(SystemExit, match="deadline_seconds"):
        rc.run(arguments(out, resume=True, deadline=100.0))

    rc.run(arguments(out, resume=True))
    assert without_processes.asked[10:] == ["w4-h0.9-d0-a8-reduction-fake-s0", "w4-h0.9-d0-a8-full-fake-s0"]
    lines = jsonl(out / "runs.jsonl")
    assert len(lines) == 12 and sum(line["stalled"] for line in lines) == 1  # nothing made is dropped
    assert sum(not line["valid"] for line in lines) == 1
    assert len({line["manifest_sha256"] for line in lines}) == 1  # one seed, one manifest
    assert len(jsonl(out / "requests.jsonl")) == 11 * 4

    runs = list(csv.DictReader((out / "runs.csv").open()))
    assert len(runs) == 12 and sum(r["used"] == "True" for r in runs) == 10
    assert [r["used"] for r in runs if r["line"] == "reduction" and r["position"] == "2"] == ["False", "True"]
    sweep = {(r["line"], r["position"]): r for r in csv.DictReader((out / "sweep.csv").open())}
    assert len(sweep) == 10 and sweep[("base", "8")]["latency_mean_s"] == "89.5"  # 88 to 91 s
    assert sweep[("base", "8")]["reasoning_per_request"] == "11"
    pairs = {(p["position"], p["step"], p["metric"]): p for p in csv.DictReader((out / "pairs.csv").open())}
    assert float(pairs[("8", "base -> reduction", "latency_mean_s")]["mean_difference"]) == -40.0
    assert float(pairs[("8", "ssi -> base", "latency_mean_s")]["mean_difference"]) == -10.0
    assert float(pairs[("8", "base -> repair", "latency_mean_s")]["mean_difference"]) == -20.0
    assert ("8", "prefix -> base", "latency_mean_s") not in pairs
    summary = (out / "summary.md").read_text()
    assert "no output" in summary and "No real model was called" in summary
    assert not re.search(r"[^\x00-\x7f]", summary)

    # Everything is there: nothing runs again.
    rc.run(arguments(out, resume=True))
    assert len(without_processes.asked) == 12 and len(jsonl(out / "runs.jsonl")) == 12
    capsys.readouterr()


def test_the_figure(tmp_path, monkeypatch):
    sys.path.insert(0, str(TAU_BENCH.parent / "final-report" / "scripts"))
    try:
        plot = pytest.importorskip("plot_eval_ablation")
    finally:
        sys.path.pop(0)
    # The figure's runs are the stage's with --arrivals-per-min 5.
    run = rc.chosen_runs(arguments(tmp_path, stage="eval-ablation", arrivals_per_min=5.0))[0]
    assert plot.CONDITION == run.condition.key(0.0) and [line for line, _, _ in plot.BARS] == list(ab.LINES)
    behind = [plot.TASK8.get(line, line) for line in ab.LINES]  # the runner's lines, of --lines
    assert behind == ["ssi", "base", "repair", "pushdown", "early"]
    latencies = [90.0, 100.0, 110.0]  # of the three requests of every bar
    data = tmp_path / "eval-ablation-pg"
    data.mkdir()
    with (data / "sweep.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["condition", *plot.COLUMNS, "runs", "batch_s"])
        writer.writeheader()
        for a in ab.POSITIONS:
            for i, line in enumerate(behind):
                writer.writerow({"condition": plot.CONDITION, "position": a, "line": line, "latency_mean_s": 100 - 20 * i,
                                 "latency_run_min_s": 90 - 20 * i, "latency_run_max_s": 110 - 20 * i,
                                 "requests": 3, "booked": 3, "runs": 1, "batch_s": 90,
                                 "latency_all_p95_s": plot.percentile(latencies, .95)})
        writer.writerow({"condition": rc.SMOKE.key(0.0), "position": 8, "line": "base", "latency_mean_s": 25})
    (data / "requests.jsonl").write_text("".join(
        json.dumps({"config": f"{plot.CONDITION}-a{a}-{line}-fake", "latency": seconds}) + "\n"
        for a in ab.POSITIONS for line in behind for seconds in latencies))
    monkeypatch.setattr(sys, "argv", ["plot", "--data", str(tmp_path), "--out-dir", str(tmp_path / "figures"), "task8"])
    plot.main()
    assert {p.name for p in (tmp_path / "figures").iterdir()} == {"ablation.pdf", "ablation.png", "ablation.csv"}
    drawn = list(csv.DictReader((tmp_path / "figures" / "ablation.csv").open()))
    assert len(drawn) == 20
    assert {(r["booked_per_min"], float(r["success_rate"]), float(r["latency_all_p99_s"])) for r in drawn} == {
        ("2.00", 1.0, round(plot.percentile(latencies, .99), 2))}


def test_the_tpcc_figure(tmp_path, monkeypatch):
    sys.path.insert(0, str(TAU_BENCH.parent / "final-report" / "scripts"))
    try:
        plot = pytest.importorskip("plot_eval_ablation")
    finally:
        sys.path.pop(0)
    assert list(plot.TPCC) == list(ab.LINES)
    # A bar is the same of Dory's settings in both workloads.
    assert plot.TPCC == {line: (x.variant.replace("long-ssi", "postgres"), x.early_validation)
                         for line, x in ab.LINES.items()}

    def run(s: float, line: str, seed: int, **changes: Any) -> dict:
        method, early = plot.TPCC[line]
        mean = 10.0 * (5 - list(plot.TPCC).index(line)) + seed - 43
        return {"run": f"agents-{method}-early-{early}", "method": method, "skewness": s,
                **({"early_validation": early} if early else {}),
                "seed": seed, "warehouses": 8, "offered_per_min": 64.0, "deadline_s": 300.0, "planned": 128,
                "submitted": 128, "succeeded": 126, "timed_out": 2, "completed_per_min": 60.0,
                "model_calls_per_request": 5.5, "latency_capped_s": {"avg": mean, "p95": 2 * mean, "p99": 300.0},
                "dory": {"early_repairs": 4 if early == "repair" else 0, "repairs": 9, "deviations": 5, "conflicts": 1}
                if early else None,
                **changes}

    for s in plot.SKEWNESS:
        # Long-SSI's bar is Figure 6's run of the point; its runs in the ablation's own sets are not read.
        directory = tmp_path / plot.FIGURE6.format(s)
        directory.mkdir()
        (directory / "agents.jsonl").write_text(json.dumps(run(s, "ssi", 42)) + "\n")
        for r, seed in enumerate(plot.SEEDS, 1):
            # full's runs are older ones, with the 100 s deadline that none of their requests reached.
            for name, lines, changes in (("", ["full"], {"deadline_s": 100.0, "succeeded": 128, "timed_out": 0}),
                                         ("dl300-", list(plot.TPCC)[:-1], {})):
                directory = tmp_path / f"eval-ablation-tpcc-{name}s{s:g}-pg-r{r}"
                directory.mkdir()
                (directory / "agents.jsonl").write_text(
                    "".join(json.dumps(run(s, x, seed, **changes)) + "\n" for x in lines))
    monkeypatch.setattr(sys, "argv", ["plot", "--data", str(tmp_path), "--out-dir", str(tmp_path / "figures"), "tpcc"])
    plot.main()
    drawn = list(csv.DictReader((tmp_path / "figures" / "ablation-tpcc.csv").open()))
    assert len(drawn) == 20 and [r["line"] for r in drawn[:5]] == list(plot.TPCC)
    base = drawn[1]
    assert (base["latency_mean_s"], base["latency_run_min_s"], base["latency_run_max_s"]) == ("40.00", "39.0", "41.0")
    assert (drawn[0]["runs"], drawn[0]["requests"], drawn[0]["latency_mean_s"]) == ("1", "128", "49.00")
    assert (drawn[0]["early_repairs"], drawn[0]["timed_out"], drawn[4]["timed_out"]) == ("0", "2", "0")
    assert (base["requests"], base["success_rate"], base["early_repairs"], drawn[2]["early_repairs"]) == (
        "384", "0.9844", "0", "12")

    # Another load, an older deadline that a request reached, or a run that is missing, is an error and not a bar.
    (directory / "agents.jsonl").write_text(json.dumps(run(2.5, "base", 44, deadline_s=100.0)) + "\n")
    with pytest.raises(SystemExit, match="timed out at 100 s"):
        plot.main()
    (directory / "agents.jsonl").write_text(json.dumps(run(2.5, "base", 44, offered_per_min=32.0)) + "\n")
    with pytest.raises(SystemExit, match="figure's settings"):
        plot.main()
    (directory / "agents.jsonl").write_text("")
    with pytest.raises(SystemExit, match="no run of base at s = 2.5, seed 44, repair at s = 2.5, seed 44"):
        plot.main()


def test_the_run_script(tmp_path):
    out = tmp_path / "out"
    script = TAU_BENCH.parent / "final-report" / "scripts" / "eval-ablation-run.sh"
    environ = {**os.environ, "PY": "echo", "OUT": str(out)}
    environ.pop("TASK8_DATABASE_URL", None)
    subprocess.run(["bash", str(script), "sweep", "--positions", "8"], cwd=TAU_BENCH, env=environ, check=True,
                   capture_output=True)
    given = shlex.split(Path(f"{out}.runner.log").read_text())
    assert given[:3] == ["-m", "premise_bench.task8_openai_agents_ablation_compare", "run"]
    options = dict(zip(given[3::2], given[4::2]))
    assert options == {"--stage": "eval-ablation", "--sampled-latency": str(CALIBRATION.relative_to(TAU_BENCH)),
                       "--output": str(out), "--positions": "8"}
    refused = subprocess.run(["bash", str(script), "sweep"], cwd=TAU_BENCH, capture_output=True, text=True,
                             env={**environ, "TASK8_DATABASE_URL": "mssql+pyodbc://host/db"})
    assert refused.returncode == 1 and "PostgreSQL" in refused.stderr


# ============================================================
# A request's exposure window
# ============================================================

def test_the_window_of_the_committing_v():
    # A repair that claimed the search: the window starts at the earlier run's observation.
    events = [("run", 0.0), ("search", 1.0), ("run", 4.0), ("commit", 9.0)]
    assert ab.window(events) == {"search_at": 1.0, "commit_at": 9.0, "seconds": 8.0, "search_missed": False}
    # V failed at COMMIT once, then committed; the search ran again in between.
    events = [("run", 0.0), ("search", 1.0), ("commit", 3.0), ("run", 3.5), ("search", 4.0), ("commit", 6.0)]
    assert ab.window(events)["search_at"] == 4.0
    # An early miss counts only in the run whose V committed.
    assert ab.window([("run", 0), ("search", 1), ("search_miss", 2), ("commit", 5)])["search_missed"] is True
    assert ab.window([("run", 0), ("search", 1), ("search_miss", 2), ("run", 3), ("commit", 5)])["search_missed"] is False
    assert ab.window([("run", 0.0), ("search", 1.0)]) is None
    assert ab.window([("run", 0.0), ("commit", 1.0)]) is None


def fare(row: str, end: float, price_from: int, price_to: int, outcome: str = "committed") -> dict:
    return {"kind": "price_change", "row": row, "end": end, "outcome": outcome,
            "price_from": price_from, "price_to": price_to}


def test_the_writes_inside_a_window():
    record = {"window": {"search_at": 10.0, "commit_at": 20.0, "seconds": 10.0, "search_missed": False}}
    events = [
        fare("2024-08-04", 9.0, 170, 174),                      # before the search
        fare("2024-08-04", 12.0, 174, 177),
        fare("2024-08-05", 13.0, 160, 161),                     # another row
        fare("2024-08-04", 14.0, 177, 180, outcome="failed"),   # not committed
        fare("2024-08-04", 18.0, 177, 174),
        fare("2024-08-04", 21.0, 174, 176),                     # after V's commit
        {"kind": "seat_hold", "row": "2024-08-04", "end": 15.0, "outcome": "committed"},
        {"kind": "ops_retime", "row": "2024-08-04", "end": 16.0, "outcome": "committed"},
    ]
    assert rc.window_fields(record, "2024-08-04", events) == {
        "window_seconds": 10.0, "search_missed": False, "window_fare_changes": 2,
        "window_fare_returned": True, "window_seat_holds": 1,
    }
    assert rc.window_fields(record, "2024-08-04", events[:2])["window_fare_returned"] is False
    assert rc.window_fields(record, "2024-08-04", [])["window_fare_returned"] is False
    without = rc.window_fields(record, "2024-08-04", None)  # no b_oltp
    assert without["window_seconds"] == 10.0 and without["window_fare_changes"] is None
    assert rc.window_fields({}, "2024-08-04", events)["window_seconds"] is None
    manifest = {"requests": [{"date": "2024-08-04"}] * 3 + [{"date": "2024-08-05"}]}
    assert rc.hot_row(manifest) == "2024-08-04"
    assert rc.hot_fare_rate(events, manifest, 30.0) == round(4 / 30, 6)
