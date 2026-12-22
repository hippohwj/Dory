"""
Experiment 2(c)'s family on the OpenAI Agents SDK
(task8_openai_agents_history, its launcher and its runner), without a
database:

- install(K) and uninstall(): the classes (a review a class), the
  instructions (step 2 opens every reservation; dory-c2's bound and the
  fare's handle follow K), one tool call a turn; K = 1 changes nothing;
- a request of K = 3 and of K = 7 run by the SDK's Runner on canned tools
  and the fake model, with the program's turn limit: K + 4 calls (N = K + 3 and the profile's), the reservations opened in the listed order, then
  task 8's search, booking and reply for the most recent trip on the route,
  the same reply as task 8 gives with that trip alone; result_of finds the
  trip among the reservations opened;
- dory-c2's calls by the fake model: the reservations opened without
  observe, then the search, the booking and the reply on the handle the
  search returned;
- the runner: its methods, stages and call count in task8_history_compare's
  tables; N is K + 3 and does not count the profile's call; a plain run
  whose request makes one call less is not valid;
- final-report/scripts/eval-task8-run.sh's e6 point and the calibration script's history
  part, as the runner reads them;

and with a database (PostgreSQL through TAU2_POSTGRES_*, or the SQL Server
TASK8_DATABASE_URL names; the database TASK8_DATABASE, by default
tau2_task8_agents_test, as task8_openai_agents' tests):

- every method at K = 3 in this process: every request booked in N = K + 3
  calls besides the profile's (plain), the other reservations inserted and unchanged, the run
  marked with its K;
- plain with dory-c2's tools at K = 7, the calibration's configuration: 11
  model calls, beyond the SDK's default turn limit;
- the runner on a small matrix (K = 1 and 3), each method in a process of
  its own: every run valid.

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m pytest -q tests/test_task8_openai_agents_history.py
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

os.environ.setdefault("TASK8_DATABASE", "tau2_task8_agents_test")

import pytest

pytest.importorskip("agents", reason="needs openai-agents")
pytest.importorskip("dory_openai_agents", reason="needs dory-openai-agents")

import dory
from agents import Agent, OpenAIChatCompletionsModel, Runner, function_tool, set_tracing_disabled
from openai import AsyncOpenAI, DefaultAsyncHttpxClient

from premise_bench import task8_common as t8
from premise_bench import task8_compare as compare
from premise_bench import task8_history as hist
from premise_bench import task8_history_compare as history_compare
from premise_bench import task8_openai_agents as agents
from premise_bench import task8_openai_agents_history as family
from premise_bench import task8_openai_agents_history_compare as runner

TAU_BENCH = Path(__file__).resolve().parents[1]

ROUTE_FLIGHTS = ["HAT139", "HAT271", "HAT289"]
OTHERS = [("HAT020", "ORD", "DTW"), ("HAT049", "ORD", "DEN"), ("HAT093", "ORD", "ATL")]


@pytest.fixture(autouse=True)
def nothing_installed():
    yield
    if family._installed["history"] is not None:
        family.uninstall()


# ============================================================
# What the tools return
# ============================================================

def details(row: dict) -> dict:
    """get_reservation_details' answer for a row of task8_history.other_reservations()."""

    return {
        "reservation_id": row["reservation_id"],
        "user_id": row["user_id"],
        "origin": row["origin"],
        "destination": row["destination"],
        "flight_type": "one_way",
        "cabin": "economy",
        "flights": [{"flight_number": row["flight_number"], "origin": row["origin"],
                     "destination": row["destination"], "date": row["date"], "price": row["price"]}],
        "passengers": [{k: row[k] for k in ("first_name", "last_name", "dob")}],
        "payment_history": [{"payment_id": row["payment_id"], "amount": row["price"]}],
        "created_at": row["created_at"],
        "total_baggages": 0,
        "nonfree_baggages": 0,
        "insurance": "no",
        "status": None,
    }


def seen(history: int = 3) -> dict:
    """What the tools return for request 1 of a K-reservation family."""

    req = hist.make_manifest(history, 40, "private", seed=0)["requests"][0]
    ids = t8.fixture_ids(1)
    person = t8.customer(1)
    trip = details({
        "reservation_id": ids["historical_reservation_id"], "user_id": ids["customer_id"],
        "origin": t8.ORIGIN, "destination": t8.DESTINATION, "created_at": t8.PAST_CREATED_AT,
        "flight_number": t8.TARGET_FLIGHT, "date": t8.PAST_DATE, "price": t8.PAST_PRICE,
        **person, "payment_id": ids["credit_card_id"],
    })
    others = [details(r) for r in hist.other_reservations(1, history, ROUTE_FLIGHTS, OTHERS)]
    user = {
        "user_id": ids["customer_id"],
        "name": {"first_name": person["first_name"], "last_name": person["last_name"]},
        "dob": person["dob"],
        "payment_methods": {
            ids["certificate_id"]: {"source": "certificate", "id": ids["certificate_id"], "amount": 500.0},
            ids["credit_card_id"]: {"source": "credit_card", "id": ids["credit_card_id"], "brand": "visa",
                                    "last_four": "1001"},
        },
        "saved_passengers": [],
        "reservations": [trip["reservation_id"], *(r["reservation_id"] for r in others)],
    }
    search = [
        {"flight_number": "HAT139", "origin": t8.ORIGIN, "destination": t8.DESTINATION, "status": "available",
         "available_seats": {"business": 7, "economy": 1, "basic_economy": 7},
         "prices": {"business": 395, "economy": 114, "basic_economy": 65}},
        {"flight_number": t8.TARGET_FLIGHT, "origin": t8.ORIGIN, "destination": t8.DESTINATION,
         "status": "available", "available_seats": {"business": 14, "economy": 400, "basic_economy": 20},
         "prices": {"business": 338, "economy": t8.TARGET_PRICE, "basic_economy": 83}},
    ]
    return {"req": req, "user": user, "trip": trip, "reservations": {r["reservation_id"]: r for r in [trip, *others]},
            "search": search}


# ============================================================
# install
# ============================================================

def test_install_points_the_program_at_the_family_and_back():
    before = {name: getattr(agents, name) for name in family._AGENTS}
    common_before = (t8.prepare_business_database, t8.business_check)

    family.install(7, {})
    assert agents.STAGES == (
        "lookup_user", "pick_history", *(f"review_history_{i}" for i in range(1, 7)),
        "search_params", "confirm_booking", "final_response",
    )
    assert len(agents.STAGES) == 11
    assert agents.MAX_TURNS == 11 + 5  # task 8: 5 calls, the SDK's 10 turns
    assert agents.model_settings().parallel_tool_calls is False
    for name in ("INSTRUCTIONS", "C2A_INSTRUCTIONS", "C2_INSTRUCTIONS"):
        text = getattr(agents, name)
        assert "open every reservation their profile lists" in text and "earlier trip, read that" not in text
    c2 = agents.C2_INSTRUCTIONS
    assert agents.C2_MARK in c2 and "10 tool calls at most" in c2
    assert "fare_9_HAT271" in c2 and "fare_3_" not in c2
    assert t8.STAGES == hist.STAGES  # task8_history's names in task8_common
    family.uninstall()

    assert {name: getattr(agents, name) for name in family._AGENTS} == before
    assert (t8.prepare_business_database, t8.business_check) == common_before
    assert t8.STAGES == hist._TASK8["STAGES"]


def test_k1_changes_nothing_of_the_program():
    from agents.run_config import DEFAULT_MAX_TURNS

    before = {name: getattr(agents, name) for name in family._AGENTS}
    family.install(1, {})
    assert {name: getattr(agents, name) for name in family._AGENTS} == before
    assert agents.MAX_TURNS == DEFAULT_MAX_TURNS
    assert family.stages(1) == agents.STAGES
    with pytest.raises(RuntimeError):
        family.install(3, {})


def test_k_comes_from_the_environment():
    family.install(environ={"TASK8_HISTORY": "5"})
    assert family._installed["history"] == 5 and len(agents.STAGES) == 9
    family.uninstall()
    with pytest.raises(ValueError):
        family.install(environ={"TASK8_HISTORY": str(hist.MAX_HISTORY + 1)})


# ============================================================
# A request on canned tools, run by the SDK's Runner
# ============================================================

def canned_agent(data: dict, model: Any, calls: list) -> Agent:
    """The family's agent with task 8's four tools answering from data, as the program's tools are called."""

    @function_tool(failure_error_function=None)
    def get_user_details(user_id: str) -> str:
        """The customer's profile."""
        calls.append(("get_user_details", user_id))
        return agents.dump(data["user"])

    @function_tool(failure_error_function=None)
    def get_reservation_details(reservation_id: str) -> str:
        """A reservation."""
        calls.append(("get_reservation_details", reservation_id))
        return agents.dump(data["reservations"][reservation_id])

    @function_tool(failure_error_function=None)
    def search_direct_flight(origin: str, destination: str, date: str, flight_number: str | None = None) -> str:
        """The direct flights."""
        calls.append(("search_direct_flight", (origin, destination, date)))
        return agents.dump(data["search"])

    @function_tool(failure_error_function=None)
    def book_reservation(
        user_id: str, origin: str, destination: str, flight_type: str, cabin: str,
        flights: list[agents.Flight], passengers: list[agents.Passenger], payment_methods: list[agents.Payment],
        total_baggages: int, nonfree_baggages: int, insurance: str,
    ) -> str:
        """Book a reservation."""
        calls.append(("book_reservation", [dict(f) for f in flights]))
        return agents.dump({
            "reservation_id": data["req"]["new_booking_id"],
            "flights": [{**dict(flights[0]), "origin": origin, "destination": destination, "price": t8.TARGET_PRICE}],
            "passengers": [dict(p) for p in passengers],
            "payment_history": [dict(p) for p in payment_methods],
        })

    return Agent(
        name="task8", instructions=agents.INSTRUCTIONS, model=model,
        tools=[get_user_details, get_reservation_details, search_direct_flight, book_reservation],
        model_settings=agents.model_settings(),
    )


def run_canned(data: dict) -> tuple[Any, list, list]:
    """The request on the canned tools with the fake model: the run, the tool calls and the requests sent."""

    set_tracing_disabled(True)
    server = dory.FakeLLMServer(agents.fake_answer, latency_seconds=(0.0, 0.0)).start()
    try:
        client = AsyncOpenAI(base_url=server.base_url, api_key="fake", max_retries=0,
                             http_client=DefaultAsyncHttpxClient(trust_env=False))
        calls: list = []
        agent = canned_agent(data, OpenAIChatCompletionsModel(model="fake", openai_client=client), calls)
        result = Runner.run_sync(agent, agents.request_input(data["req"]), max_turns=agents.MAX_TURNS)
        return result, calls, list(server.requests)
    finally:
        server.stop()


@pytest.mark.parametrize("history", [3, 7])
def test_a_request_opens_every_reservation_and_books_the_trip(history):
    data = seen(history)
    family.install(history, {})
    result, calls, sent = run_canned(data)
    items = [item.to_input_item() for item in result.new_items]
    record = agents.result_of(data["req"], items, result.final_output)
    stages = [agents.STAGES[sum(1 for m in r.messages if m.get("role") == "tool")] for r in sent]
    family.uninstall()

    assert calls == [
        ("get_user_details", data["req"]["customer_id"]),
        *(("get_reservation_details", rid) for rid in data["user"]["reservations"]),
        ("search_direct_flight", (t8.ORIGIN, t8.DESTINATION, data["req"]["date"])),
        ("book_reservation", [{"flight_number": t8.TARGET_FLIGHT, "date": data["req"]["date"]}]),
    ]
    assert len(sent) == history + 4 and stages == list(family.stages(history))
    assert all(r.body.get("parallel_tool_calls") is False for r in sent)
    assert record["outcome"] == "booked" and record["search_seats"] == 400

    # Task 8 with the trip alone gives the same booking and reply.
    task8 = {**data, "user": {**data["user"], "reservations": [data["trip"]["reservation_id"]]},
             "req": t8.make_manifest(40, "private", seed=0)["requests"][0]}
    expected, task8_calls, _ = run_canned(task8)
    assert result.final_output == expected.final_output
    assert calls[-1] == task8_calls[-1]


def test_result_of_reads_the_trip_whichever_is_opened_last():
    data = seen(3)
    family.install(3, {})
    order = list(reversed(data["user"]["reservations"]))  # the trip opened last of the three
    items: list[dict] = []
    for i, rid in enumerate(order):
        items += [{"type": "function_call", "call_id": f"r{i}", "name": "get_reservation_details",
                   "arguments": json.dumps({"reservation_id": rid})},
                  {"type": "function_call_output", "call_id": f"r{i}",
                   "output": agents.dump(data["reservations"][rid])}]
    items += [{"type": "function_call", "call_id": "s", "name": "search_direct_flight", "arguments": "{}"},
              {"type": "function_call_output", "call_id": "s", "output": agents.dump(data["search"])}]
    first = [item for item in items if item["call_id"] not in ("r0", "r1")]  # only the trip opened

    with_others = agents.result_of(data["req"], items, "nothing booked")
    assert with_others == agents.result_of(data["req"], first, "nothing booked")
    assert with_others["search_seats"] == 400 and with_others["outcome"] == "rejected"
    # Opened in the listed order, the last one opened is not the trip; task 8's result_of would read it.
    listed = [items[4], items[5], items[2], items[3], items[0], items[1], *items[6:]]
    assert family._AGENTS["result_of"](data["req"], listed, "x")["search_seats"] is None
    assert agents.result_of(data["req"], listed, "x")["search_seats"] == 400


# ============================================================
# dory-c2's calls by the fake model
# ============================================================

def chat(system: str, messages: list[dict], c2: bool = True) -> dory.ChatRequest:
    tools = [{"type": "function", "function": {"name": name}} for name in
             ("get_user_details", "get_reservation_details", "search_direct_flight", "book_reservation",
              *(("inspect",) if c2 else ()))]
    sent = ({"role": "system", "content": system}, *messages)
    return dory.ChatRequest(model="fake", messages=tuple(sent), body={"tools": tools, "messages": list(sent)})


def test_dory_c2_opens_the_reservations_then_searches_books_and_replies_on_the_handle():
    data = seen(3)
    family.install(3, {})
    messages: list[dict] = [{"role": "user", "content": agents.request_input(data["req"])}]
    made = []
    fare = {"$ref": "fare_5_HAT271"}
    for _ in range(10):
        answer = agents.fake_answer(chat(agents.C2_INSTRUCTIONS, messages))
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
            output = [{"flight_number": t8.TARGET_FLIGHT, "seats_for_2": True, "seats_for_1": True,
                       "two_fares_fit": True, "fare": fare}]
        else:
            output = {"booked": True}
        messages += [{"role": "assistant", "content": None},
                     {"role": "tool", "content": agents.dump(output)}]
    family.uninstall()

    names = [name for name, _ in made]
    assert names == ["get_user_details", *["get_reservation_details"] * 3, "search_direct_flight",
                     "book_reservation", "reply"]
    assert [args["reservation_id"] for name, args in made if name == "get_reservation_details"] \
        == data["user"]["reservations"]
    assert all("observe" not in args for name, args in made if name == "get_reservation_details")
    search = made[4][1]
    assert search["flight_number"] == t8.TARGET_FLIGHT and search["bind"] == [{"name": "fare", "path": "prices.economy"}]
    assert made[5][1]["payment_methods"][0]["amount"] == {"$expr": "fare_5_HAT271 * 2"}
    assert "{{fare_5_HAT271 * 2}}" in made[6][1]


# ============================================================
# The runner
# ============================================================

@pytest.fixture
def installed_runner(monkeypatch: pytest.MonkeyPatch):
    """The runner's tables on copies, so the other tests' runners are left as they are."""

    monkeypatch.setattr(history_compare, "METHODS", dict(history_compare.METHODS))
    monkeypatch.setattr(history_compare, "STAGES", dict(history_compare.STAGES))
    monkeypatch.setattr(history_compare, "EXACT_CALLS", history_compare.EXACT_CALLS)
    monkeypatch.setattr(history_compare, "CALLS_BEYOND_K", history_compare.CALLS_BEYOND_K)
    monkeypatch.setattr(history_compare, "UNCOUNTED_STAGES", history_compare.UNCOUNTED_STAGES)
    monkeypatch.setattr(compare, "PROTECTED", compare.PROTECTED)
    monkeypatch.setattr(compare, "METHODS", compare.METHODS)
    runner.install()


def stage_matrix(stage: str, **given: Any) -> tuple[dict, argparse.Namespace]:
    args = argparse.Namespace(
        stage=stage, histories=None, workers=None, policies=None, reasoning_seconds=None, seeds=None,
        requests_per_worker=None, methods=",".join(runner.VARIANTS), llm=None, llm_model=None,
        llm_base_url=None, deadline=None, **given,
    )
    resolved = history_compare.resolved(args)
    return history_compare.matrix(resolved), resolved


def test_the_runner_s_tables(installed_runner):
    assert set(history_compare.METHODS) == set(runner.VARIANTS)
    assert history_compare.METHODS["dory-c2"] == (runner.LAUNCHER, ["--variant", "dory-c2"])
    assert history_compare.CALLS_BEYOND_K == 3 and history_compare.EXACT_CALLS == ("plain",)
    assert history_compare.UNCOUNTED_STAGES == ("lookup_user",)
    assert {"long-cache", "dory-c2"} <= set(compare.PROTECTED)

    chosen, resolved = stage_matrix("eval-complexity")
    assert chosen["histories"] == [1, 3, 5, 7]
    assert (chosen["workers"], chosen["policies"], chosen["requests_per_worker"]) == ([16], ["hotspot:0.9"], 3)
    assert chosen["llm"]["backend"] == "fake" and resolved.deadline == 5400.0

    chosen, resolved = stage_matrix("eval-calibration")
    assert (chosen["histories"], chosen["workers"], chosen["requests_per_worker"]) == ([7], [10], 10)
    assert chosen["policies"] == ["hotspot:0"] and chosen["llm"]["model"] == "gpt-4o"


def ran(history: int, calls: int, method: str = "plain") -> dict:
    manifest = hist.make_manifest(history, 1, "private", seed=0, requests_per_worker=1)
    record = {"request_id": manifest["requests"][0]["request_id"], "outcome": "booked", "latency": 20.0,
              "pool_waits": {"seconds": 0.0},
              "reasoning": {"lookup_user": 1, **{f"call_{i}": 1 for i in range(calls - 1)}}}
    result = {
        "records": [record], "system_database": {"expected": 1, "found": 1, "missing": [], "unexpected": []},
        "workflows": {record["request_id"]: "SUCCESS"}, "business_check": [], "consistency_check": [],
        "batch_seconds": 20.0, "pools": {}, "manifest_sha256": manifest["sha256"], "llm": None,
        "history": history,
    }
    return manifest, {"exit_code": 0, "process_seconds": 21.0, "result": result}


def test_n_is_the_paper_s_and_plain_must_make_it(installed_runner):
    """K = 3: N = 6, the paper's; a plain request makes 7 model calls, the profile's and N."""

    for calls, valid in ((7, True), (6, False), (8, False)):
        manifest, done = ran(3, calls)
        line = history_compare.run_line("plain", "run", 3, 1, "private", 0.0, 0, manifest, done, None, "key")
        assert line["calls_per_task"] == 6 and line["history"] == 3
        assert line["valid"] is valid, line["problems"]
    manifest, done = ran(3, 9)
    assert history_compare.run_line("dory-c2", "run", 3, 1, "private", 0.0, 0, manifest, done, None, "key")["valid"]


# ============================================================
# The run scripts
# ============================================================

def script_command(tmp_path: Path, script: str, args: list[str], **env: str) -> list[str]:
    out = tmp_path / "out"
    environ = {**os.environ, "PY": "echo", "OUT": str(out), **env}
    environ.pop("TASK8_DATABASE_URL", None)
    subprocess.run(["bash", str(TAU_BENCH.parent / "final-report" / "scripts" / script), *args], cwd=TAU_BENCH, env=environ,
                   check=True, capture_output=True)
    return environ, out


def test_the_e6_point(tmp_path: Path):
    _, out = script_command(tmp_path, "eval-task8-run.sh", ["pg", "e6"])
    arguments = shlex.split(Path(f"{out}.runner.log").read_text())
    assert arguments[:3] == ["-m", "premise_bench.task8_openai_agents_history_compare", "run"]
    given = dict(zip(arguments[3::2], arguments[4::2]))
    assert given["--sampled-latency"].endswith("eval-calibration-gpt-4o/history-from-task8.json")
    assert given["--stage"] == "eval-complexity" and given["--methods"] == "plain,long-ssi,dory-c2"
    assert given["--requests-per-worker"] == "1"  # one round of the stage's 16 workers (3 a worker until 2026-12-20)


def test_the_calibration_s_history_part(tmp_path: Path):
    environ, out = script_command(tmp_path, "eval-calibration-run.sh", ["history", "1100"],
                                  TASK8_LLM_MODEL="gpt-4o")
    log = out / "history-run.runner.log"
    arguments = shlex.split(log.read_text())
    assert arguments[:3] == ["-m", "premise_bench.task8_openai_agents_history_compare", "run"]
    given = dict(zip(arguments[3::2], arguments[4::2]))
    assert given["--stage"] == "eval-calibration" and given["--methods"] == "plain"
    assert given["--llm-model"] == "gpt-4o"


# ============================================================
# With a database
# ============================================================

MSSQL = (os.environ.get("TASK8_DATABASE_URL") or "").startswith("mssql")
needs_database = pytest.mark.skipif(
    not MSSQL and not os.environ.get("TAU2_POSTGRES_HOST"),
    reason="needs TAU2_POSTGRES_HOST, or a SQL Server in TASK8_DATABASE_URL",
)


@pytest.fixture(scope="module")
def database():
    if not MSSQL:
        try:
            t8.odbc_config()
        except RuntimeError as e:
            pytest.skip(str(e))
    t8.build_template()
    return t8.TASK8_DATABASE


@pytest.fixture
def counters(monkeypatch):
    monkeypatch.setattr(t8, "REASONING_SECONDS", 0.05)
    monkeypatch.setattr(t8, "_executions", Counter())
    monkeypatch.setattr(t8, "_tool_attempts", Counter())


@needs_database
@pytest.mark.parametrize("variant,observing", [
    ("plain", None), ("plain", "c2"), ("long-ssi", "c2"), ("long-cache", "c2"), ("dory", None), ("dory-c2", None),
])
def test_every_method_books_at_k3(database, counters, variant, observing):
    family.install(3, {})
    manifest = hist.make_manifest(3, 2, "hotspot:1", seed=0, requests_per_worker=2)
    outcome = family.run(manifest, f"test-{uuid.uuid4().hex[:8]}", variant=variant, observing=observing)
    problems = t8.business_check(database, manifest, outcome["records"])
    family.uninstall()

    assert outcome["history"] == 3
    assert [r["outcome"] for r in outcome["records"]] == ["booked"] * 4, [r["detail"] for r in outcome["records"]]
    assert problems == []
    if variant == "plain":
        assert all(sum(r["reasoning"].values()) == 1 + 3 + 3 for r in outcome["records"])  # profile + N
        assert all(r["reasoning"]["review_history_2"] == 1 for r in outcome["records"])


@needs_database
def test_the_calibration_s_configuration_at_k7(database, counters):
    """plain with dory-c2's tools at K = 7: 11 model calls, more than the SDK's default 10 turns."""

    family.install(7, {})
    manifest = hist.make_manifest(7, 1, "hotspot:0", seed=0, requests_per_worker=1)
    outcome = family.run(manifest, f"test-{uuid.uuid4().hex[:8]}", variant="plain", observing="c2")
    problems = t8.business_check(database, manifest, outcome["records"])
    family.uninstall()

    record = outcome["records"][0]
    assert record["outcome"] == "booked", record["detail"]
    assert problems == [] and sum(record["reasoning"].values()) == 11


@needs_database
def test_the_runner_runs_a_small_matrix(database, tmp_path):
    output = tmp_path / "out"
    methods = "long-ssi,long-cache" if MSSQL else "plain,long-ssi,dory-c2"
    done = subprocess.run(
        [sys.executable, "-m", "premise_bench.task8_openai_agents_history_compare", "run",
         "--histories", "1,3", "--workers", "2", "--policies", "hotspot:1", "--reasoning-seconds", "0.05",
         "--requests-per-worker", "1", "--seeds", "0", "--methods", methods, "--output", str(output)],
        cwd=TAU_BENCH, env={**os.environ, "TASK8_DATABASE": database}, capture_output=True, text=True,
        timeout=900,
    )
    assert done.returncode == 0, f"{done.stdout}\n{done.stderr}"
    runs = [json.loads(line) for line in (output / "runs.jsonl").read_text().splitlines()]
    assert sorted((r["method"], r["history"]) for r in runs) == sorted(
        (m, k) for m in methods.split(",") for k in (1, 3)
    )
    for run in runs:
        assert run["valid"], (run["method"], run["history"], run["problems"])
        assert run["calls_per_task"] == run["history"] + 3 and run["outcomes"] == {"booked": 2}
    assert (output / "summary.md").exists()
