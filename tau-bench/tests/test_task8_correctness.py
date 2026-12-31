"""
Task8_correctness (task8_correctness), on the OpenAI Agents SDK, and its
launcher (task8_correctness_method):

- without a database: the manifest (a run's tasks whatever the threads,
  the rounds, their hybrid transactions and orders from the seed), the
  dependency graph and the conflict cycles on hand-written histories
  (one after another, a read overwritten and read again, ops_retime
  alone, versions against the order of the log), the accepted execution,
  the invariant, the totals of a hand-written run, the Clopper-Pearson
  interval, install() and uninstall(), and the round's gate through the
  run's hooks (the order as drawn, a search that fails and is made again);
- each mode through the launcher, as its own process, on one round of two
  tasks with a fare change placed after both searches and, in another
  run, before them: plain books at a fare the customer did not confirm,
  long-ssi and dory book what the new fare asks for; every mode does the
  round's order as it was drawn and books only once the order is done.

The method tests need the server connect_db() uses (TAU2_POSTGRES_*); they
use their own database, TASK8_DATABASE (tau2_task8_test). From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_correctness.py
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_test")

import pytest

pytest.importorskip("agents")
pytest.importorskip("dory_openai_agents")

from premise_bench import task8_common as common
from premise_bench import task8_correctness as cx
from premise_bench import task8_correctness_compare as compare
from premise_bench import task8_openai_agents as agents

TAU_BENCH = Path(__file__).resolve().parents[1]

needs_database = pytest.mark.skipif(
    not os.environ.get("TAU2_POSTGRES_HOST"),
    reason="needs TAU2_POSTGRES_HOST",
)


# ============================================================
# The manifest
# ============================================================

def test_manifest_gives_every_thread_its_share_in_rounds() -> None:
    manifest = cx.make_manifest(4, "forced-overlap", seed=0)
    spec = manifest["correctness"]
    assert len(manifest["requests"]) == cx.RUN_TASKS == 40
    assert manifest["workers"] == 4 and len(spec["rounds"]) == 10
    for k, round_spec in enumerate(spec["rounds"]):
        mine = [r for r in manifest["requests"] if r["round"] == k]
        assert sorted(r["worker_id"] for r in mine) == [0, 1, 2, 3]
        assert {r["date"] for r in mine} == {common.group_date(k)}  # the round's own date
        assert 0 <= len(round_spec["opening"]) <= cx.OPENING_MAX
        assert 0 <= len(round_spec["conflicting"]) <= cx.CONFLICTING_MAX
        assert sorted(i[1] for i in round_spec["order"] if i[0] == "search") == sorted(r["request_id"] for r in mine)
        assert sorted(i[1] for i in round_spec["order"] if i[0] == "hybrid") == list(range(len(round_spec["conflicting"])))
        for transaction in round_spec["opening"] + round_spec["conflicting"]:
            assert transaction["date"] == common.group_date(k)
    assert len({r["request_id"] for r in manifest["requests"]}) == 40
    assert all("Up to $400 in total" in r["request_text"] and r["budget"] == 400 for r in manifest["requests"])


def test_manifest_is_the_seeds_and_the_same_for_every_mode() -> None:
    assert cx.make_manifest(4, "forced-overlap", seed=3) == cx.make_manifest(4, "forced-overlap", seed=3)
    assert cx.make_manifest(4, "forced-overlap", seed=3)["sha256"] != cx.make_manifest(4, "forced-overlap", seed=4)["sha256"]
    orders = Counter(
        tuple(item[0] for item in r["order"])
        for seed in range(20) for r in cx.make_manifest(4, "forced-overlap", seed)["correctness"]["rounds"]
    )
    assert len(orders) > 10  # the timing varies from round to round


@pytest.mark.parametrize("threads, rounds", [(1, 40), (2, 20), (4, 10), (8, 5)])
def test_a_run_is_forty_tasks_whatever_the_threads(threads: int, rounds: int) -> None:
    regime = "disjoint" if threads == 1 else "forced-overlap"
    manifest = cx.make_manifest(threads, regime, seed=0)
    assert len(manifest["requests"]) == 40 and len(manifest["correctness"]["rounds"]) == rounds


def test_regimes_and_hybrid_choices() -> None:
    disjoint = cx.make_manifest(4, "disjoint", seed=0)
    assert len({r["date"] for r in disjoint["requests"]}) == 40
    assert all(not r["opening"] and not r["conflicting"] for r in disjoint["correctness"]["rounds"])

    half = cx.make_manifest(8, "overlap:0.5", seed=0)
    for k in range(5):
        dates = Counter(r["date"] for r in half["requests"] if r["round"] == k)
        assert dates[common.group_date(k)] == 4 and len(dates) == 5

    retime = cx.make_manifest(4, "disjoint", seed=0, hybrid="ops_retime")
    kinds = {t["kind"] for r in retime["correctness"]["rounds"] for t in r["opening"] + r["conflicting"]}
    assert kinds == {"ops_retime"}

    agents = cx.make_manifest(4, "forced-overlap", seed=0, hybrid="none")
    assert all(not r["opening"] and not r["conflicting"] for r in agents["correctness"]["rounds"])

    with pytest.raises(ValueError):
        cx.make_manifest(3, "forced-overlap", seed=0)  # 40 tasks do not divide among 3
    with pytest.raises(ValueError):
        cx.make_manifest(4, "hotspot:0.9", seed=0)


# ============================================================
# Hand-written histories
# ============================================================

DATE = "2024-06-01"


def read(version: str, txn: str = "t") -> dict:
    return {"kind": "cx_read", "date": DATE, "version": version, "seats": 400, "price": 191, "txn": txn}


def book(read_version: str, wrote: str | None, txn: str = "t", **fields) -> dict:
    return {
        "kind": "cx_book", "outcome": "booked" if wrote else "rejected", "date": DATE, "read": read_version,
        "wrote": wrote, "txn": txn, "passengers": 2, "confirmed": 382, "charged": 382, "price": 191,
        "committed": True, **fields,
    }


def hybrid(kind: str, replaced: str, wrote: str, index: int = 0, round_number: int = 0, **fields) -> dict:
    return {
        "phase": "conflicting", "round": round_number, "index": index, "kind": kind, "date": DATE,
        "replaced": replaced, "wrote": wrote, "committed": True, "price_before": 191, "price_after": 209,
        **fields,
    }


def graph_of(executions: dict, events: list) -> tuple[list, dict]:
    graph = cx.dependency_graph(executions, events)
    assert graph["problems"] == []
    return cx.conflict_cycles(graph["nodes"], graph["edges"]), graph["edges"]


def test_one_after_another_has_no_conflict_cycle() -> None:
    executions = {
        "a": {"read": read("v0"), "book": book("v0", "v1")},
        "b": {"read": read("v1"), "book": book("v1", "v2")},
    }
    cycles, edges = graph_of(executions, [])
    assert cycles == []
    assert ("task:a", "task:b") in edges and ("task:b", "task:a") not in edges


def test_read_overwritten_and_read_again_is_a_conflict_cycle() -> None:
    # The search read the fare, price_change replaced it, the booking read the new one.
    executions = {"a": {"read": read("v0", "search"), "book": book("v1", "v2", "booking", charged=418)}}
    cycles, edges = graph_of(executions, [hybrid("price_change", "v0", "v1")])
    assert cycles == [["hybrid:0:conflicting:0", "task:a"]]
    assert ("rw", "price", DATE) in edges[("task:a", "hybrid:0:conflicting:0")]
    assert ("wr", "price", DATE) in edges[("hybrid:0:conflicting:0", "task:a")]


def test_a_rejected_booking_that_read_the_new_fare_is_on_the_cycle_too() -> None:
    executions = {"a": {"read": read("v0", "search"), "book": book("v1", None, "booking")}}
    cycles, _ = graph_of(executions, [hybrid("price_change", "v0", "v1")])
    assert cycles == [["hybrid:0:conflicting:0", "task:a"]]


def test_two_tasks_that_searched_before_either_booked_form_a_conflict_cycle() -> None:
    executions = {
        "a": {"read": read("v0", "sa"), "book": book("v0", "v1", "ba")},
        "b": {"read": read("v0", "sb"), "book": book("v1", "v2", "bb")},
    }
    cycles, _ = graph_of(executions, [])
    assert cycles == [["task:a", "task:b"]]


def test_ops_retime_alone_makes_no_conflict_cycle() -> None:
    # The agents read neither estimated time: the retime between search and booking orders nothing.
    executions = {"a": {"read": read("v0", "search"), "book": book("v1", "v2", "booking")}}
    cycles, edges = graph_of(executions, [hybrid("ops_retime", "v0", "v1")])
    assert cycles == [] and edges == {}


def test_edges_follow_versions_not_the_order_of_the_log() -> None:
    # b's events come first in the log, but b read the version a wrote: a is before b.
    executions = {
        "b": {"read": read("v1"), "book": book("v1", "v2")},
        "a": {"read": read("v0"), "book": book("v0", "v1")},
    }
    cycles, edges = graph_of(executions, [hybrid("seat_hold", "v2", "v3", index=1), hybrid("price_change", "vx", "v0")])
    assert cycles == []
    assert ("task:a", "task:b") in edges and ("task:b", "task:a") not in edges
    assert ("hybrid:0:conflicting:0", "task:a") in edges  # the fare a read
    assert ("task:b", "hybrid:0:conflicting:1") in edges  # the seats written after b's


def test_a_version_nobody_wrote_is_a_problem() -> None:
    executions = {"a": {"read": read("v7"), "book": book("v7", "v8")}, "b": {"read": read("v1"), "book": None}}
    assert cx.dependency_graph(executions, [])["problems"]


def test_accepted_execution_is_the_committed_booking_and_its_transactions_read() -> None:
    record = {
        "request_id": "request_0001", "outcome": "booked",
        "trace": [
            read("v0", "prepare-1"), book("v0", "x1", "prepare-2", committed=False),
            read("v1", "V"), book("v1", "v2", "V"),
        ],
    }
    execution = cx.accepted_execution(record)
    assert execution["book"]["wrote"] == "v2" and execution["read"]["version"] == "v1"

    plain = {"request_id": "r", "outcome": "booked", "trace": [read("v0", "s1"), read("v0", "s2"), book("v1", "v2", "b")]}
    assert cx.accepted_execution(plain)["read"]["txn"] == "s2"  # each tool's last execution

    assert cx.accepted_execution({"request_id": "r", "outcome": "timed_out", "trace": [read("v0")]}) is None
    declined = cx.accepted_execution({"request_id": "r", "outcome": "rejected", "trace": [read("v0")]})
    assert declined == {"book": None, "read": read("v0")}
    with pytest.raises(ValueError):
        cx.accepted_execution({"request_id": "r", "outcome": "booked", "trace": [book("v0", "v1", committed=False)]})


# ============================================================
# The invariant and the totals
# ============================================================

@pytest.mark.parametrize("charged, confirmed, passengers, price, broken", [
    (382, 382, 2, 191, []),
    (209, 209, 1, 209, []),
    (418, 382, 2, 209, ["amount", "budget", "passengers"]),  # two fares at $209, quoted at $191
    (348, 382, 2, 174, ["amount"]),  # the fare fell: within the budget, not the amount confirmed
    (191, 209, 1, 191, ["amount", "passengers"]),  # booked alone, though two fares fit now
])
def test_invariant_violations(charged: int, confirmed: int, passengers: int, price: int, broken: list) -> None:
    event = {"charged": charged, "confirmed": confirmed, "passengers": passengers, "price": price}
    assert cx.invariant_violations(event, 400) == broken


def test_clopper_pearson() -> None:
    assert cx.clopper_pearson(0, 100)[0] == 0.0
    assert cx.clopper_pearson(0, 100)[1] == pytest.approx(0.0362, abs=0.0002)
    assert cx.clopper_pearson(0, 15)[1] == pytest.approx(0.218, abs=0.001)
    low, high = cx.clopper_pearson(5, 10)
    assert low == pytest.approx(0.187, abs=0.001) and high == pytest.approx(0.813, abs=0.001)
    assert cx.clopper_pearson(10, 10) == (pytest.approx(0.692, abs=0.001), 1.0)


def record(request_id: str, round_number: int, outcome: str, trace: list, detail: str | None = None) -> dict:
    return {
        "request_id": request_id, "round": round_number, "outcome": outcome, "detail": detail, "trace": trace,
        "reasoning": {"pick_history": 1, "search_params": 1, "confirm_booking": 1, "final_response": 1},
        "latency": 4.0,
    }


def test_analyze_counts_what_a_hand_written_run_holds() -> None:
    # Two rounds of two tasks. Round 0: a searched, the fare rose, b searched; a books two at the new
    # fare (one violation, a conflict cycle), b books alone. Round 1: c books, d's booking is rejected.
    manifest = {
        "requests": [
            {"request_id": "a", "round": 0, "date": DATE}, {"request_id": "b", "round": 0, "date": DATE},
            {"request_id": "c", "round": 1, "date": "2024-06-02"}, {"request_id": "d", "round": 1, "date": "2024-06-02"},
        ],
        "correctness": {"budget": 400, "rounds": [
            {"round": 0, "opening": [], "conflicting": [{}], "order": []},
            {"round": 1, "opening": [], "conflicting": [{}], "order": []},
        ]},
    }
    other = "2024-06-02"

    def on(event: dict, date: str) -> dict:
        return {**event, "date": date}

    result = {
        "batch_seconds": 9.0,
        "records": [
            record("a", 0, "booked", [read("v0", "sa"), book("v1", "v2", "ba", charged=418, price=209)]),
            record("b", 0, "booked", [read("v1", "sb"), book("v2", "v3", "bb", passengers=1, confirmed=209, charged=209, price=209)]),
            record("c", 1, "booked", [on(read("w0", "sc"), other), on(book("w1", "w2", "bc", charged=418, confirmed=418, price=209, passengers=1), other)]),
            record("d", 1, "rejected", [on(read("w0", "sd"), other), on(book("w2", None, "bd"), other)],
                   detail="not enough seats on flight HAT271"),
        ],
        "hybrid": {"check": [], "events": [
            hybrid("price_change", "v0", "v1", round_number=0),
            on(hybrid("price_change", "w0", "w1", round_number=1), other),
        ]},
        "correctness": {"rounds": [
            {"round": 0, "start": 0.0, "end": 4.0, "order": [
                {"item": "search", "request_id": "a", "searched": True}, {"item": "hybrid", "index": 0},
                {"item": "search", "request_id": "b", "searched": True}]},
            {"round": 1, "start": 4.0, "end": 9.0, "order": [
                {"item": "search", "request_id": "c", "searched": True},
                {"item": "search", "request_id": "d", "searched": True}, {"item": "hybrid", "index": 0}]},
        ]},
    }
    analysis = cx.analyze(result, manifest)
    totals = analysis["totals"]
    assert analysis["problems"] == []
    assert (totals["tasks"], totals["rounds"]) == (4, 2)
    # a: amount, budget, passengers; c: one passenger at $209 charged $418 breaks the budget
    assert totals["inv"] == 2 and totals["rejected"] == 1
    assert totals["serializable_rounds"] == 0 and totals["invariant_rounds"] == 0 and totals["clean_rounds"] == 0
    assert totals["completed"] == 4 and totals["reasoning_calls"] == 16
    assert totals["latency_mean"] == 4.0 and totals["run_seconds"] == 9.0
    by_task = {t["request_id"]: t for t in analysis["tasks"]}
    assert by_task["a"]["violation"] == ["amount", "budget", "passengers"] and by_task["a"]["on_cycle"]
    assert by_task["b"]["violation"] == [] and by_task["d"]["outcome"] == "rejected"
    assert [by_task[r]["fare_changed_after_search"] for r in "abcd"] == [True, False, True, True]
    assert [r["cycle"] for r in analysis["rounds"]] == [True, True]
    assert [r["seconds"] for r in analysis["rounds"]] == [4.0, 5.0]


def test_install_changes_task8_only_while_installed() -> None:
    names = ("run_workers", "TOOLS", "business_check", "RECORD_SEARCH_PRICE")
    before = {name: getattr(common, name) for name in names}
    hooks = agents.HOOKS
    with cx.installed():
        assert common.run_workers is cx.run_workers and isinstance(agents.HOOKS, cx.GateHooks)
        assert common.TOOLS["book_reservation"] is cx.recorded_book
        assert common.TOOLS["get_user_details"] is before["TOOLS"]["get_user_details"]
        with pytest.raises(RuntimeError):
            cx.install()
    assert {name: getattr(common, name) for name in names} == before and agents.HOOKS is hooks


# ============================================================
# The round's gate, through the run's hooks
# ============================================================

SEARCH, BOOK = SimpleNamespace(name="search_direct_flight"), SimpleNamespace(name="book_reservation")


def test_outside_a_run_the_hooks_wait_for_nothing() -> None:
    hooks, context = cx.GateHooks(), SimpleNamespace(context={"request_id": "request_0001"})
    asyncio.run(hooks.on_agent_start(context, None))
    for tool in (SEARCH, BOOK):
        asyncio.run(hooks.on_tool_start(context, None, tool))
        asyncio.run(hooks.on_tool_end(context, None, tool, "[]"))


def test_the_gate_keeps_the_rounds_order_when_a_search_is_made_again(monkeypatch) -> None:
    """
    Three tasks; b's first search fails and its run starts again (a long
    transaction aborted in it). The searches and the hybrid transaction
    come in the drawn order, b's turn is given up, its second search and
    everyone's booking wait for nobody but the order's end.
    """

    log: list[str] = []
    hybrid = SimpleNamespace(commit=lambda *a: log.append("hybrid") or {"t": 0.0})
    spec = {"round": 0, "conflicting": [{}],
            "order": [["search", "b"], ["search", "c"], ["hybrid", 0], ["search", "a"]]}
    gate = cx.RoundGate(spec, hybrid)
    monkeypatch.setattr(cx, "_run", [SimpleNamespace(gate_of=lambda request_id: gate)])
    hooks = cx.GateHooks()

    def task(name: str, fails: int = 0) -> None:
        context = SimpleNamespace(context={"request_id": name})
        for attempt in range(fails + 1):
            asyncio.run(hooks.on_agent_start(context, None))
            asyncio.run(hooks.on_tool_start(context, None, SEARCH))
            log.append(f"search {name}{attempt}")
            if attempt < fails:
                time.sleep(0.05)
                continue
            asyncio.run(hooks.on_tool_end(context, None, SEARCH, "[]"))
            asyncio.run(hooks.on_tool_start(context, None, BOOK))
            assert gate.finished
            log.append(f"book {name}")

    gate.start()
    threads = [threading.Thread(target=task, args=args, daemon=True) for args in (("a",), ("b", 1), ("c",))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
        assert not thread.is_alive()
    first = [entry for entry in log if entry in ("search a0", "search b0", "search c0", "hybrid")]
    assert first == ["search b0", "search c0", "hybrid", "search a0"]
    assert min(log.index(f"book {name}") for name in "abc") > log.index("search a0")
    assert [(i["item"], i.get("request_id"), i.get("searched")) for i in gate.report()["order"]] == [
        ("search", "b", False), ("search", "c", True), ("hybrid", None, None), ("search", "a", True)]


def test_the_modes_run_the_reports_methods_on_the_scripted_model(monkeypatch) -> None:
    monkeypatch.setenv("TASK8_LLM", "real")
    monkeypatch.setenv("TASK8_SAMPLED_LATENCY", "replay.jsonl.gz")
    for mode, variant in {"plain": "plain", "long-ssi": "long-ssi", "dory": "dory-c2"}.items():
        assert compare.MODES[mode] == variant and variant in agents.VARIANTS
        env = compare.mode_environment(mode, 1.0)
        assert (env["TASK8_OBSERVING"], env["TASK8_EARLY_VALIDATION"], env["TASK8_REASONING_SECONDS"]) == ("c2", "repair", "1")
        assert not any(name.startswith(("TASK8_LLM", "TASK8_SAMPLED")) for name in env)


# ============================================================
# Each mode on one round, as its own process
# ============================================================

@pytest.fixture(scope="module")
def template() -> None:
    """The template of the tests' database, built when it is missing."""

    common.build_template()


def one_round(placed: str) -> dict:
    """
    Two tasks on one date. The round opens with a fare rise to $191 (two
    fares fit $400) and has one more rise, to $209 (only the customer
    flies), placed after both searches or before them.
    """

    manifest = cx.make_manifest(2, "forced-overlap", seed=0, hybrid="none", tasks=2)
    body = {k: v for k, v in manifest.items() if k != "sha256"}
    date = body["requests"][0]["date"]
    rise = {"kind": "price_change", "date": date, "params": {"direction": "up"}}
    searches = [["search", r["request_id"]] for r in body["requests"]]
    body["correctness"]["hybrid"] = "mix"
    body["correctness"]["rounds"] = [{
        "round": 0, "opening": [rise], "conflicting": [rise],
        "order": [*searches, ["hybrid", 0]] if placed == "after" else [["hybrid", 0], *searches],
    }]
    return {**body, "sha256": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()}


def run_mode(tmp_path: Path, mode: str, manifest: dict) -> tuple[dict, dict]:
    """The mode on the manifest in a process of its own: its output and analyze's verdicts."""

    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    out = tmp_path / f"{mode}.json"
    done = subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_correctness_method", "--mode", mode,
         "--manifest", str(path), "--run-id", f"cx-test-{uuid.uuid4().hex[:8]}", "--out", str(out),
         "--deadline", "120"],
        cwd=TAU_BENCH,
        env={**compare.mode_environment(mode, 0.05), "TASK8_DATABASE": os.environ["TASK8_DATABASE"]},
        capture_output=True, text=True, timeout=600,
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-4000:]
    result = json.loads(out.read_text())
    assert result["business_check"] == [] and result["hybrid"]["check"] == []
    analysis = cx.analyze(result, manifest)
    assert analysis["problems"] == []
    return result, analysis


def the_round_went_as_drawn(result: dict, manifest: dict) -> None:
    spec = manifest["correctness"]["rounds"][0]
    done = result["correctness"]["rounds"][0]
    assert [[i["item"], i.get("request_id", i.get("index"))] for i in done["order"]] == spec["order"]
    assert all(i.get("searched", True) for i in done["order"])
    bookings = [e for r in result["records"] for e in r["trace"] if e["kind"] == "cx_book"]
    assert bookings and all(e["t"] >= done["finished"] for e in bookings)
    # The order began only when both tasks had made the calls before the search, ...
    first_calls = [
        [e for e in r["trace"] if e["kind"] == "reason" and e["stage"] in ("pick_history", "search_params")][:2]
        for r in result["records"]
    ]
    assert all(len(calls) == 2 and calls[1]["start"] + calls[1]["seconds"] <= done["order_started"] for calls in first_calls)
    # ... and the conflicting transaction was committed after it began.
    conflicting = [e for e in result["hybrid"]["events"] if e["phase"] == "conflicting"]
    assert all(done["order_started"] <= e["t"] <= done["finished"] for e in conflicting)
    assert [e["price_after"] for e in result["hybrid"]["events"]] == [191, 209]


AFTER = {
    # mode: Inv., tasks on a conflict cycle, passengers and charge of each booking
    "plain": (2, 2, (2, 418)),
    "long-ssi": (0, 0, (1, 209)),
    "dory": (0, 0, (1, 209)),
}


@needs_database
@pytest.mark.parametrize("mode", list(AFTER))
def test_a_fare_change_after_the_searches(template, tmp_path, mode) -> None:
    manifest = one_round("after")
    result, analysis = run_mode(tmp_path, mode, manifest)
    the_round_went_as_drawn(result, manifest)
    inv, on_cycle, booking = AFTER[mode]
    totals = analysis["totals"]
    assert (totals["inv"], totals["cycle_tasks"]) == (inv, on_cycle)
    assert totals["outcomes"] == {"booked": 2} and totals["rejected"] == 0
    assert all(t["fare_changed_after_search"] for t in analysis["tasks"])
    assert [(t["passengers"], t["charged"]) for t in analysis["tasks"]] == [booking, booking]
    assert len(result["consistency_check"]) == inv  # by the audit table, at the family's budget
    if mode == "plain":  # two fares at $209: not the amount confirmed, over the budget, one passenger too many
        assert all(t["violation"] == ["amount", "budget", "passengers"] for t in analysis["tasks"])
    calls = [t["reasoning_calls"] for t in analysis["tasks"]]
    if mode == "plain":
        assert calls == [5, 5]
    elif mode == "dory":
        assert calls == [6, 6]  # the decision again, before anything was booked
    else:
        assert min(calls) >= 9  # at least one whole attempt lost: its four calls before the booking


@needs_database
@pytest.mark.parametrize("mode", list(AFTER))
def test_a_fare_change_before_the_searches(template, tmp_path, mode) -> None:
    manifest = one_round("before")
    result, analysis = run_mode(tmp_path, mode, manifest)
    the_round_went_as_drawn(result, manifest)
    totals = analysis["totals"]
    assert (totals["inv"], totals["rejected"], totals["completed"]) == (0, 0, 2)
    assert result["consistency_check"] == []
    assert [(t["passengers"], t["charged"]) for t in analysis["tasks"]] == [(1, 209), (1, 209)]
    assert not any(t["fare_changed_after_search"] for t in analysis["tasks"])
    calls = [t["reasoning_calls"] for t in analysis["tasks"]]
    if mode == "long-ssi":
        # Its transactions began before the change: both attempts are lost, though neither read a stale fare.
        assert min(calls) >= 9 and totals["cycle_tasks"] == 0
    elif mode == "dory":
        assert calls == [5, 5] and totals["cycle_tasks"] == 0
    else:
        # Both searched before either booked: the seats alone order them both ways.
        assert calls == [5, 5] and totals["cycle_tasks"] == 2

