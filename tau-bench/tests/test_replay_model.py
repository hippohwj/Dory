"""
premise_bench.replay_model without a database: replay files built from the
committed calibration calls (task 8's and TPC-C's), and each sample's real
answer replayed into other requests' conversations of the same form.

- a task 8 call draws the latency sampled_model.Sampler draws from the
  calibration built from the same calls;
- the conversation of the SDK's model input is the conversation of the
  chat completions request it becomes (facts and skeleton);
- task 8: a call's replayed answer is the other request's real answer; a
  reply names the other request's customer, companion and date;
- TPC-C: replayed calls name only the other request's items, all of them
  where the sample named all of its own, with its quantities and its
  latest order; a raw reply's numbered lines follow the other request's
  new order; dory-c2's reply names its handle;
- a call draws a sample with the request's number of items, else the
  nearest; no sample of the conversation's form: no draw;
- a replayed answer comes back from the ModelResponse it is made into.

From tau-bench/:

    PYTHONPATH=src python -m pytest -q tests/test_replay_model.py
"""

from __future__ import annotations

import gzip
import json
import random
import re
from pathlib import Path

import pytest

pytest.importorskip("agents", reason="needs openai-agents")

from premise_bench import replay_model as rm
from premise_bench import sampled_model as sm

HERE = Path(__file__).resolve().parent
TASK8 = HERE.parent / "results" / "eval-calibration-gpt-4o"
TPCC = HERE.parents[1] / "agent-tpcc" / "results" / "eval-calibration-gpt-4o"
TPCC_CALLS = [TPCC / "tpcc-raw.calls.jsonl", TPCC / "tpcc-c2.calls.jsonl"]

if not (TASK8 / "task8.calls.jsonl").exists() or not all(p.exists() for p in TPCC_CALLS):
    pytest.skip("needs the calibration calls", allow_module_level=True)


@pytest.fixture(scope="module")
def task8(tmp_path_factory: pytest.TempPathFactory) -> dict:
    data = rm.build("task8", [TASK8 / "task8.calls.jsonl"], "task8-openai-agents-c2", "gpt-4o", "stage", ["2026-12-19"])
    path = tmp_path_factory.mktemp("replay") / "task8-replay.json"
    path.write_text(json.dumps(data))
    return {"data": data, "path": path}


@pytest.fixture(scope="module")
def tpcc(tmp_path_factory: pytest.TempPathFactory) -> dict:
    data = rm.build("tpcc", TPCC_CALLS, "agent-tpcc-w1", "gpt-4o", "class", ["2026-12-19"])
    path = tmp_path_factory.mktemp("replay") / "tpcc-replay.json"
    path.write_text(json.dumps(data))
    return {"data": data, "path": path}


def items_of(messages: list[dict]) -> list[dict]:
    """A chat completions conversation as the SDK holds it: its model input items."""

    items: list[dict] = []
    for m in messages:
        if m["role"] == "user":
            items.append({"role": "user", "content": m["content"]})
        elif m["role"] == "assistant" and m.get("tool_calls"):
            for c in m["tool_calls"]:
                items.append({"type": "function_call", "call_id": c["id"], "name": c["function"]["name"],
                              "arguments": c["function"]["arguments"]})
        elif m["role"] == "tool":
            items.append({"type": "function_call_output", "call_id": m["tool_call_id"], "output": m["content"]})
    return items


def exchanges(calls: Path, limit: int = 60) -> list[tuple[dict, list[dict]]]:
    """Calls with the messages of their exchange: (call, messages)."""

    by_seq = {}
    with gzip.open(calls.with_name(calls.name.replace(".calls.jsonl", ".exchanges.jsonl.gz")), "rt") as f:
        for line in f:
            e = json.loads(line)
            by_seq[e["seq"]] = e
    rows = [json.loads(line) for line in calls.read_text().splitlines() if line.strip()]
    rows = [r for r in rows if r.get("exchanges") and not r.get("error")]
    picked = random.Random(3).sample(rows, min(limit, len(rows)))
    return [(r, by_seq[r["exchanges"][-1]]["request_body"]["messages"]) for r in picked]


def test_task8_draws_the_calibrations_latencies(task8: dict) -> None:
    sampler = sm.Sampler(sm.load(TASK8 / "task8.json"), 0)
    replay = rm.load(task8["path"], 0)
    for request in (f"request_{i:04d}" for i in range(1, 41)):
        for stage in replay.samples:
            for _ in range(2):
                assert replay.draw(request, stage) == sampler.draw(request, stage)


@pytest.mark.parametrize("calls", [TASK8 / "task8.calls.jsonl", *TPCC_CALLS], ids=["task8", "tpcc-raw", "tpcc-c2"])
def test_the_sdks_input_is_the_same_conversation(calls: Path) -> None:
    from agents.models.chatcmpl_converter import Converter

    rules = rm.Task8 if calls.name.startswith("task8") else rm.TPCC
    for _, messages in exchanges(calls):
        items = items_of(messages)
        # The SDK sends one assistant message a turn, as the real model's request had.
        sent = [m for m in Converter.items_to_messages(items) if m.get("role") == "assistant"]
        assert [len(m.get("tool_calls") or []) for m in sent] == [
            len(m["tool_calls"]) for m in messages if m["role"] == "assistant"]
        a, b = rm.conversation_of_messages(messages), rm.conversation_of_items(items)
        assert a == b
        assert rules.facts(a) == rules.facts(b) and rules.skeleton(a) == rules.skeleton(b)


def test_task8_replayed_calls_are_the_other_requests_answer(task8: dict) -> None:
    rng = random.Random(1)
    for cls, entry in task8["data"]["classes"].items():
        samples = entry["samples"]
        for a in rng.sample(samples, 25):
            for b in rng.sample(samples, 8):
                scripted = b["scripted"] or b["answer"]
                assert rm.Task8.eligible(a, scripted)
                made = rm.Task8.answer(a, b["facts"], scripted)
                if a["answer"]["calls"]:
                    assert sm.agreement(made, b["answer"]) == (True, True), (cls, a["source"], b["source"])
                    continue
                fa, fb = a["facts"], b["facts"]
                for who in ("customer", "companion"):
                    old = f"{fa[who]['first_name']} {fa[who]['last_name']}"
                    new = f"{fb[who]['first_name']} {fb[who]['last_name']}"
                    if old in a["answer"]["text"]:
                        assert new in made["text"]
                for old, new in zip(rm.date_forms(fa["date"]), rm.date_forms(fb["date"])):
                    if old in a["answer"]["text"]:
                        assert new in made["text"]
                assert fb["companion"]["dob"] in made["text"] or fa["companion"]["dob"] not in a["answer"]["text"]


def _items(call: dict) -> list[int]:
    return [e["item_id"] for e in call["arguments"]["items"]]


def test_tpcc_replayed_calls_name_the_requests_items(tpcc: dict) -> None:
    rng = random.Random(2)
    for cls, entry in tpcc["data"]["classes"].items():
        samples = entry["samples"]
        for a in rng.sample(samples, min(30, len(samples))):
            if not a["answer"]["calls"]:
                continue
            same = [b for b in samples if b["skeleton"] == a["skeleton"]]
            for b in rng.sample(same, min(8, len(same))):
                fa, fb = a["facts"], b["facts"]
                made = rm.TPCC.answer(a, fb, None)["calls"]
                for tool in rm.ITEM_TOOLS:
                    old = [c["arguments"]["item_id"] for c in a["answer"]["calls"] if c["name"] == tool]
                    new = [c["arguments"]["item_id"] for c in made if c["name"] == tool]
                    assert set(new) <= set(fb.get("items") or [])
                    if old and sorted(old) == sorted(fa["items"]):  # the sample asked about every item
                        assert sorted(new) == sorted(fb["items"])
                for real, call in zip([c for c in a["answer"]["calls"] if c["name"] == "get_order_lines"],
                                      [c for c in made if c["name"] == "get_order_lines"]):
                    assert rm._same(call["arguments"]["order_id"], fb["latest"])
                placed = [c for c in made if c["name"] == "place_new_order"]
                if placed:
                    real = next(c for c in a["answer"]["calls"] if c["name"] == "place_new_order")
                    assert set(_items(placed[0])) <= set(fb["items"])
                    if sorted(_items(real)) == sorted(fa["items"]):
                        assert sorted(_items(placed[0])) == sorted(fb["items"])
                    copied = all(e["quantity"] == rm._clamp(fa["quantity"][str(e["item_id"])])
                                 for e in real["arguments"]["items"])
                    if copied:
                        assert all(e["quantity"] == rm._clamp(fb["quantity"][str(e["item_id"])])
                                   for e in placed[0]["arguments"]["items"])


@pytest.mark.parametrize("prefix", ["", "c2/"])
def test_with_more_warehouses_a_line_is_supplied_from_the_stock_shown(
        tpcc: dict, prefix: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The samples' one warehouse supplies itself; at 8 the healthiest of the two after the customer's does."""

    monkeypatch.setattr(rm.TPCC, "warehouses", 8)
    classes = tpcc["data"]["classes"]
    items = {str(k): 5 for k in range(101, 108)}
    order = {"warehouse_id": 7, "district_id": 3, "order_id": 9}
    lines = [{"item_id": int(k), "quantity": q} for k, q in items.items()]
    before = [[{"name": "get_latest_order", "arguments": {}, "result": {"order": order}}],
              [{"name": "get_order_lines", "arguments": {"order_id": 9}, "result": lines if prefix else {"lines": lines}}]]
    # Warehouses 8 and 1 come after 7: level decides (high at 50, medium at 20), then the lower warehouse.
    stock = {101: (90, 40), 102: (40, 90), 103: (60, 99), 104: (30, 10), 105: (10, 30), 106: (10, 19), 107: (50, 49)}
    supplier = {101: 8, 102: 1, 103: 1, 104: 8, 105: 1, 106: 1, 107: 8}

    def rows(item: int) -> object:
        pair = [{"warehouse_id": w, "stock_quantity": n} for w, n in zip((8, 1), stock[item])]
        if prefix:
            return [{"warehouse_id": r["warehouse_id"], "high": r["stock_quantity"] >= 50,
                     "medium": r["stock_quantity"] >= 20} for r in pair]
        return {"warehouses": pair}

    user = "Create a new follow-up order for Customer 5\n(Warehouse 7, District 3)."
    asked = 0
    for sample in classes[prefix + "inspect_items"]["samples"]:
        new = rm.TPCC.facts({"user": user, "turns": before})
        for call in rm.TPCC.answer(sample, new, None)["calls"]:
            if call["name"] == "find_alternative_warehouses":
                assert call["arguments"]["warehouse_ids"] == [8, 1]
                asked += 1
    assert asked > 100
    inspected = [{"name": "find_alternative_warehouses", "arguments": {"item_id": i, "warehouse_ids": [8, 1]},
                  "result": rows(i)} for i in stock]
    new = rm.TPCC.facts({"user": user, "turns": [*before, inspected]})
    placed = 0
    for sample in classes[prefix + "place_new_order"]["samples"]:
        for call in rm.TPCC.answer(sample, new, None)["calls"]:
            if call["name"] == "place_new_order":
                assert all(e["supply_warehouse_id"] == supplier[e["item_id"]] for e in call["arguments"]["items"])
                placed += 1
    assert placed > 50


def test_tpcc_reply_follows_the_new_order(tpcc: dict) -> None:
    rng = random.Random(4)
    samples = tpcc["data"]["classes"]["reply"]["samples"]
    checked = 0
    for a in rng.sample(samples, 40):
        for b in rng.sample(samples, 8):
            text = rm.TPCC.answer(a, b["facts"], None)["text"]
            la, lb = a["facts"]["placed"]["order_lines"], b["facts"]["placed"]["order_lines"]
            numbered = [int(n) for n in re.findall(r"(?m)^[ \t]*(\d+)\.[ \t]", text)]
            assert numbered == list(range(1, len(numbered) + 1))
            if len(re.findall(r"(?m)^[ \t]*\d+\.[ \t]", a["answer"]["text"])) == len(la):
                assert len(numbered) == len(lb)
                checked += 1
            for line in lb:
                if line["item_name"] and any(x["item_name"] in a["answer"]["text"] for x in la):
                    assert line["item_name"] in text
            gone = {x["item_name"] for x in la} - {x["item_name"] for x in lb}
            assert not any(name in text for name in gone)
            if str(a["facts"]["placed"]["order_id"]) in a["answer"]["text"]:
                assert str(b["facts"]["placed"]["order_id"]) in text
    assert checked > 100


def test_c2_reply_names_the_requests_handle(tpcc: dict) -> None:
    samples = tpcc["data"]["classes"]["c2/reply"]["samples"]
    for a in samples[:30]:
        for b in samples[:30]:
            made = rm.TPCC.answer(a, b["facts"], None)["text"]
            if re.sub(r"\{\{\w+\}\}", "", a["answer"]["text"]) == re.sub(r"\{\{\w+\}\}", "", b["answer"]["text"]):
                assert made == b["answer"]["text"]


def test_a_call_draws_the_requests_number_of_items(tpcc: dict) -> None:
    replay = rm.load(tpcc["path"], 0)
    samples = replay.samples["inspect_items"]
    for k, a in enumerate(samples[:40]):
        conversation = {"user": "Create a new follow-up order for Customer 7\n(Warehouse 1, District 2).",
                        "turns": [[{"name": "get_latest_order", "arguments": {}, "result": {"order": {
                            "order_id": 99, "warehouse_id": 1}}}]]}
        for n in (5, 9, 14, 15):
            lines = [{"item_id": 1000 + i, "quantity": 3} for i in range(n)]
            conversation["turns"].append([{"name": "get_order_lines", "arguments": {"order_id": 99},
                                           "result": {"lines": lines}}])
            picked = replay.pick(f"r{k}", "inspect_items", conversation)
            conversation["turns"].pop()
            assert picked is not None
            have = {s["count"] for s in samples}
            assert samples[picked.index]["count"] == (n if n in have else max(c for c in have if c < n))
            got = [c["arguments"]["item_id"] for c in picked.answer["calls"] if c["name"] == "find_alternative_warehouses"]
            assert set(got) <= {line["item_id"] for line in lines}


def test_no_sample_of_the_form_draws_nothing(task8: dict) -> None:
    replay = rm.load(task8["path"], 0)
    b = replay.samples["final_response"][0]
    _, messages = next((r, m) for r, m in exchanges(TASK8 / "task8.calls.jsonl", 200) if r["stage"] == "final_response")
    conversation = rm.conversation_of_messages(messages)
    assert replay.pick("x", "final_response", conversation, b["answer"]) is not None
    conversation["turns"][-1][0]["result"] = {"booked": False}  # the booking failed: no real call saw that
    assert replay.pick("y", "final_response", conversation, b["answer"]) is None
    # The call's latency is then drawn from the whole class, as Sampler draws it.
    assert replay.draw("y", "final_response") == sm.Sampler(sm.load(TASK8 / "task8.json"), 0).draw("y", "final_response")


def test_the_answer_comes_back_from_its_response(tpcc: dict) -> None:
    for cls in ("inspect_items", "reply", "c2/place_new_order"):
        sample = tpcc["data"]["classes"][cls]["samples"][0]
        response = rm.response(sample["answer"], sample["tokens"])
        assert sm.answer_record(response.output) == sample["answer"]
        assert sm.usage_of(response) == sample["tokens"]


def test_model_calls_keep_the_replay_note() -> None:
    from premise_bench import task8_compare

    run = {"method": "dory-c2", "run_id": "r", "config": "c", "seed": 0}
    note = {"sample": 3, "eligible": 100, "file": "task8.calls.jsonl", "line": 9, "request": "request_0004"}
    trace = [{"kind": "reason", "stage": "lookup_user", "start": 0.0, "seconds": 1.0, "replay": note},
             {"kind": "reason", "stage": "final_response", "start": 1.0, "seconds": 1.0, "replay": "scripted"},
             {"kind": "tool", "name": "get_user_details"}]
    lines = task8_compare.model_call_lines(run, {"records": [{"request_id": "request_0001", "trace": trace}]})
    assert [l["replay"] for l in lines] == [note, "scripted"]
