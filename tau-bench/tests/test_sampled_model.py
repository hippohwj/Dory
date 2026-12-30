"""
premise_bench.sampled_model without a database, and task 8's use of it:

- a calibration file built from recorded calls reads back, its classes in
  order, calls with an error or a retry left out of the latencies;
- the Sampler draws the same latency for the same (seed, request, class,
  n) in any order of calls, and n counts a request's calls of a class;
- cost() prices calls by their classes' mean tokens;
- agreement(): exact and by decision (observe and bind left out, an
  expression or a handle reference as such, parallel calls as a set, two
  text replies agree);
- CachedModel answers a request sent again without the model, per request,
  until it forgets the request;
- task 8's Models.compare: the fake model's answer agrees with itself.

From tau-bench/:

    PYTHONPATH=src:external/tau2-bench/src:../dory-openai-agents:../dory-core:../toolspec \\
        python -m pytest -q tests/test_sampled_model.py
"""

from __future__ import annotations

import asyncio
import gzip
import json
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("agents", reason="needs openai-agents")

from agents import Model, ModelSettings
from agents.models.interface import ModelTracing

from premise_bench import sampled_model as sm


def calls(cls: str, seconds: list[float], **fields: Any) -> list[dict[str, Any]]:
    return [
        {"stage": cls, "model_seconds": s, "prompt_tokens": 1000, "cached_tokens": 200, "completion_tokens": 50,
         "served_model": "gpt-4o-2024-11-20", "agreed": True, "exact": i % 2 == 0, "request_id": f"r{i}", **fields}
        for i, s in enumerate(seconds)
    ]


@pytest.fixture
def calibration(tmp_path: Path) -> sm.Calibration:
    recorded = calls("lookup_user", [0.5, 0.6, 0.7]) + calls("pick_history", [1.0, 2.0, 3.0, 4.0])
    recorded.append({**recorded[0], "retries": 1, "model_seconds": 9.0})
    recorded.append({**recorded[0], "error": "APIConnectionError", "model_seconds": 9.0})
    data = sm.build(recorded, "task8-c2", "gpt-4o", "stage", "model_seconds", ["2026-12-19"],
                    classes=["lookup_user", "pick_history"])
    path = tmp_path / "calibration.json"
    path.write_text(json.dumps(data))
    return sm.load(path)


def test_build_and_load(calibration: sm.Calibration) -> None:
    assert list(calibration.classes) == ["lookup_user", "pick_history"]
    lookup = calibration.classes["lookup_user"]
    assert lookup.seconds == (0.5, 0.6, 0.7) and lookup.calls == 3
    assert lookup.agreed == 3 and lookup.exact == 2
    assert calibration.served_models == ("gpt-4o-2024-11-20",)
    raw = json.loads(Path(calibration.path).read_text())
    assert raw["classes"]["lookup_user"]["left_out"] == 2


def test_build_wants_every_class() -> None:
    with pytest.raises(ValueError, match="final_response"):
        sm.build(calls("lookup_user", [1.0]), "w", "m", "stage", "model_seconds", ["2026-12-19"],
                 classes=["lookup_user", "final_response"])


def test_sampler_is_the_same_in_any_order(calibration: sm.Calibration) -> None:
    one, two = sm.Sampler(calibration, 0), sm.Sampler(calibration, 0)
    first = [one.draw("request_0001", "pick_history") for _ in range(5)]
    two.draw("request_0002", "pick_history")
    two.draw("request_0001", "lookup_user")
    second = [two.draw("request_0001", "pick_history") for _ in range(5)]
    assert first == second
    assert [n for _, n in first] == [0, 1, 2, 3, 4]
    assert all(s in calibration.classes["pick_history"].seconds for s, _ in first)
    other = sm.Sampler(calibration, 1)
    draws = [other.draw(f"request_{i:04d}", "pick_history")[0] for i in range(40)]
    assert len(set(draws)) > 1
    with pytest.raises(ValueError, match="no class"):
        one.draw("request_0001", "final_response")


def test_cost(calibration: sm.Calibration) -> None:
    priced = sm.cost({"lookup_user": 2, "pick_history": 1}, calibration)
    assert priced["calls"] == 3
    # 3 calls of 800 uncached + 200 cached prompt tokens and 50 completion tokens, at GPT-4o's price.
    assert priced["dollars"] == pytest.approx(3 * (800 * 2.5 + 200 * 1.25 + 50 * 10) / 1e6)


def call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"type": "function_call", "name": name, "arguments": json.dumps(arguments), "call_id": "c"}


def test_agreement() -> None:
    scripted = sm.answer([call("search", {"date": "2024-06-01", "observe": [{"name": "a", "expr": "x"}]})])
    worded = sm.answer([call("search", {"date": "2024-06-01", "observe": [{"name": "b", "expr": "x > 1"}]})])
    assert sm.agreement(worded, scripted) == (True, False)
    assert sm.agreement(scripted, scripted) == (True, True)
    other = sm.answer([call("search", {"date": "2024-06-02"})])
    assert sm.agreement(other, scripted) == (False, False)
    charge = sm.answer([call("book", {"amount": {"$expr": "2 * fare"}, "n": 2.0})])
    charged = sm.answer([call("book", {"amount": {"$expr": "fare * 2"}, "n": 2})])
    assert sm.agreement(charged, charge) == (True, False)
    both = sm.answer([call("a", {"i": 1}), call("b", {"i": 2})])
    swapped = sm.answer([call("b", {"i": 2}), call("a", {"i": 1})])
    assert sm.agreement(swapped, both) == (True, True)
    text = sm.answer([{"type": "message", "content": [{"type": "output_text", "text": "Booked."}]}])
    reply = sm.answer([{"type": "message", "content": [{"type": "output_text", "text": "Done, booked."}]}])
    assert sm.agreement(reply, text) == (True, True)
    assert sm.agreement(reply, both) == (False, False)


class Counting(Model):
    """A model that answers with the number of the call."""

    def __init__(self) -> None:
        self.calls = 0

    async def get_response(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        return {"answer": self.calls}

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError


def test_cached_model() -> None:
    inner = Counting()
    current = {"request": "r1"}
    hits: list[str] = []
    cached = sm.CachedModel(inner, lambda: current["request"], lambda r, a, k: hits.append(r))
    settings = ModelSettings(temperature=0)

    def ask(text: str) -> Any:
        items = [{"role": "user", "content": text}]
        return asyncio.run(cached.get_response("sys", items, settings, [], None, [], ModelTracing.DISABLED))

    assert ask("a") == {"answer": 1}
    assert ask("a") == {"answer": 1} and hits == ["r1"]
    assert ask("b") == {"answer": 2}
    current["request"] = "r2"
    assert ask("a") == {"answer": 3}  # another request's cache
    cached.forget("r1")
    current["request"] = "r1"
    assert ask("a") == {"answer": 4}
    current["request"] = None
    assert ask("a") == {"answer": 5} and ask("a") == {"answer": 6}  # no request: no cache
    assert (cached.hits, cached.misses) == (1, 4)


def test_request_digest_names_tools_by_what_the_model_is_told() -> None:
    class Tool:
        def __init__(self, invoke: Any) -> None:
            self.name, self.description, self.params_json_schema = "t", "d", {"type": "object"}
            self.strict_json_schema, self.on_invoke_tool = True, invoke

    first = sm.request_digest(("sys", [], ModelSettings(), [Tool(lambda: 1)]), {})
    second = sm.request_digest(("sys", [], ModelSettings(), [Tool(lambda: 2)]), {})
    assert first == second
    assert first != sm.request_digest(("other", [], ModelSettings(), [Tool(lambda: 1)]), {})


def test_task8_compare_agrees_with_the_fake_model() -> None:
    pytest.importorskip("dory_openai_agents", reason="needs dory-openai-agents")
    from premise_bench import task8_common as t8
    from premise_bench import task8_openai_agents as agents

    models = agents.Models(0)
    try:
        req = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)["requests"][0]
        items = [{"role": "user", "content": agents.request_input(req)}]
        args = ("instructions", items, ModelSettings(), [], None, [], ModelTracing.DISABLED)

        async def both() -> dict[str, Any]:
            response = await models.model().get_response(*args)
            return await models.compare(response, *args)

        assert asyncio.run(both()) == {"agreed": True, "exact": True}
    finally:
        models.stop()


def read_exchanges(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt") as f:
        return [json.loads(line) for line in f]


def test_the_recorder_sees_every_request(tmp_path: Path) -> None:
    """Through http_client(): the cap, the served model and each exchange whole, also from the client's copies
    (the SDK sends through with_options when it does the retrying), an HTTP error included; no key or URL."""

    import dory
    from openai import AsyncOpenAI, RateLimitError

    server = dory.FakeLLMServer(lambda request: "ok", latency_seconds=(0.0, 0.0)).start()
    try:
        exchanges = sm.Exchanges(tmp_path / "x.jsonl.gz")
        client = AsyncOpenAI(base_url=server.base_url, api_key="secret-key", max_retries=0,
                             http_client=sm.http_client(sm.Cap(3), exchanges, trust_env=False))
        messages = [{"role": "system", "content": "be brief"}, {"role": "user", "content": "hello"}]
        tools = [{"type": "function", "function": {"name": "f", "parameters": {"type": "object"}}}]

        async def go() -> list[dict[str, Any]]:
            noted = []
            with sm.note(request="r1", stage="lookup_user") as served:
                await client.chat.completions.create(model="gpt-4o", messages=messages, tools=tools, temperature=0)
                noted.append(dict(served))
            server.fail_next(1, 429)
            with sm.note(request="r1", stage="pick_history") as served:
                with pytest.raises(RateLimitError):
                    await client.with_options(max_retries=0).chat.completions.create(model="gpt-4o", messages=messages)
                await client.with_options(timeout=5).chat.completions.create(model="gpt-4o", messages=messages)
                noted.append(dict(served))
            with pytest.raises(sm.CapReached):
                await client.chat.completions.create(model="gpt-4o", messages=messages)
            return noted

        noted = asyncio.run(go())
        exchanges.close()
    finally:
        server.stop()
    assert noted[0]["served_model"] == "gpt-4o" and noted[0]["exchanges"] == [1]
    assert noted[1]["exchanges"] == [2, 3]
    lines = read_exchanges(tmp_path / "x.jsonl.gz")
    assert [line["seq"] for line in lines] == [1, 2, 3]  # the refused fourth was never sent
    first, failed, retried = lines
    assert (first["request"], first["stage"], first["status"]) == ("r1", "lookup_user", 200)
    body = first["request_body"]
    assert body["messages"] == messages and body["tools"] == tools and body["temperature"] == 0
    assert first["response_body"]["choices"][0]["message"]["content"] == "ok"
    assert first["response_body"]["model"] == "gpt-4o" and first["seconds"] > 0 and first["started_at"] > 0
    assert (failed["status"], failed["stage"], retried["status"]) == (429, "pick_history", 200)
    assert "error" in failed["response_body"]
    raw = gzip.open(tmp_path / "x.jsonl.gz", "rt").read()
    assert "secret-key" not in raw and server.base_url.split("//")[1] not in raw


def test_a_connection_error_is_an_exchange_too(tmp_path: Path) -> None:
    from openai import APIConnectionError, AsyncOpenAI

    exchanges = sm.Exchanges(tmp_path / "x.jsonl")
    client = AsyncOpenAI(base_url="http://127.0.0.1:1/v1", api_key="k", max_retries=0,
                         http_client=sm.http_client(None, exchanges, trust_env=False))

    async def go() -> dict[str, Any]:
        with sm.note(request="r2", stage="final_response") as served:
            with pytest.raises(APIConnectionError):
                await client.chat.completions.create(model="gpt-4o", messages=[{"role": "user", "content": "hi"}])
            return dict(served)

    served = asyncio.run(go())
    exchanges.close()
    [line] = [json.loads(x) for x in (tmp_path / "x.jsonl").read_text().splitlines()]
    assert line["error"] == "ConnectError" and line["request"] == "r2" and "status" not in line
    assert served["exchanges"] == [1] and "served_model" not in served


def test_an_answer_record_keeps_calls_and_text() -> None:
    record = sm.answer_record([
        call("search", {"date": "2024-06-01"}),
        {"type": "message", "content": [{"type": "output_text", "text": "Booked."}]},
    ])
    assert record == {"calls": [{"name": "search", "arguments": {"date": "2024-06-01"}}], "text": "Booked."}


def test_a_cap_refuses_the_call_past_it(monkeypatch: pytest.MonkeyPatch) -> None:
    import dory
    from openai import AsyncOpenAI

    server = dory.FakeLLMServer(lambda request: "ok", latency_seconds=(0.0, 0.0)).start()
    try:
        client = AsyncOpenAI(base_url=server.base_url, api_key="k", max_retries=0,
                             http_client=sm.http_client(sm.Cap(2), trust_env=False))
        messages = [{"role": "user", "content": "hi"}]

        async def three() -> None:
            await client.chat.completions.create(model="gpt-4o", messages=messages)
            await client.chat.completions.create(model="gpt-4o", messages=messages)
            with pytest.raises(sm.CapReached):
                await client.chat.completions.create(model="gpt-4o", messages=messages)

        asyncio.run(three())
        assert len(server.requests) == 2
    finally:
        server.stop()
    monkeypatch.setenv("SOME_CAP", "5")
    assert sm.Cap.from_env("SOME_CAP").limit == 5
    monkeypatch.setenv("SOME_CAP", "")
    assert sm.Cap.from_env("SOME_CAP") is None
    monkeypatch.setenv("SOME_CAP", "x")
    with pytest.raises(SystemExit):
        sm.Cap.from_env("SOME_CAP")


def test_task8_keeps_a_real_call_whole(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """task 8's model as a calibration calls it (a fake server stands in for the real model; its first answer a
    500, tried again): the call's record and both exchanges, the answer and the agreement."""

    pytest.importorskip("dory_openai_agents", reason="needs dory-openai-agents")
    import dataclasses

    import dory
    from premise_bench import task8_common as t8
    from premise_bench import task8_openai_agents as agents

    real = dory.FakeLLMServer(agents.fake_answer, latency_seconds=(0.0, 0.0)).start()
    try:
        monkeypatch.setattr(t8, "LLM", dataclasses.replace(
            t8.LLM, backend="real", base_url=real.base_url, api_key="secret-key", model="gpt-4o", max_retries=2))
        monkeypatch.setattr(agents, "EXCHANGES", tmp_path / "plain-x.model_exchanges.jsonl.gz")
        monkeypatch.setenv("TASK8_LLM_CALL_CAP", "5")
        models = agents.Models(0)
        try:
            req = t8.make_manifest(1, "hotspot:1", seed=0, requests_per_worker=1)["requests"][0]
            items = [{"role": "user", "content": agents.request_input(req)}]
            args = ("instructions", items, ModelSettings(temperature=0), [], None, [], ModelTracing.DISABLED)
            real.fail_next(1, 500)

            async def go() -> Any:
                with t8.request_context("calibration-test-1"):
                    return await agents.TimedModel(models).get_response(*args)

            asyncio.run(go())
        finally:
            models.stop()
    finally:
        real.stop()
    events = t8.request_trace("calibration-test-1")
    [call] = [e for e in events if e["kind"] == "reason"]
    assert call["stage"] == "lookup_user" and call["retries"] == 1 and "error" not in call
    assert call["exchanges"] == [1, 2] and call["served_model"] == "gpt-4o"
    assert (call["agreed"], call["exact"]) == (True, True) and "scripted" not in call
    assert call["answer"]["calls"] and call["answer"]["calls"][0]["name"]
    assert call["seconds"] >= call["model_seconds"] > 0
    assert 0 < call["connect_seconds"] < call["model_seconds"]  # the new connection of the first request
    failed, answered = read_exchanges(tmp_path / "plain-x.model_exchanges.jsonl.gz")
    assert (failed["status"], answered["status"]) == (500, 200)
    assert answered["request"] == "calibration-test-1" and answered["stage"] == "lookup_user"
    assert failed["connect_seconds"] > 0
    assert failed["connect_seconds"] + answered["connect_seconds"] == pytest.approx(call["connect_seconds"], abs=1e-5)
    assert answered["request_body"]["messages"][0] == {"role": "system", "content": "instructions"}
    assert answered["request_body"]["temperature"] == 0
    assert "secret-key" not in gzip.open(tmp_path / "plain-x.model_exchanges.jsonl.gz", "rt").read()
    usage = agents.usage_of_request(events)
    assert usage["calls"] == 1 and usage["retries"] == 1 and "cached_tokens" in usage
    assert agents.exchanges_beside(["--manifest", "m", "--out", "runs/plain-x.json"]) == Path(
        "runs/plain-x.model_exchanges.jsonl.gz")


def test_join_turns_sums_a_split_step() -> None:
    """Consecutive calls of a joined class in one request are one sample; other classes, other requests and
    a later call of the class after another class stay apart."""

    def c(label: str, cls: str, seconds: float, agreed: bool = True, **more: Any) -> dict[str, Any]:
        return {"method": "dory-c2", "label": label, "class": cls, "model_seconds": seconds, "prompt_tokens": 100,
                "cached_tokens": 50, "completion_tokens": 10, "agreed": agreed, "exact": agreed, **more}

    calls = [
        c("t0-0", "c2/get_order_lines", 1.0), c("t0-0", "c2/inspect_items", 2.0), c("t0-0", "c2/inspect_items", 3.0),
        c("t0-0", "c2/place_new_order", 1.5), c("t0-0", "c2/inspect_items", 4.0),
        c("t1-0", "c2/inspect_items", 2.5, agreed=False), c("t2-0", "c2/inspect_items", 2.5),
        c("t2-0", "c2/inspect_items", 1.0, error="CapReached"), c("t2-0", "c2/reply", 1.0), c("t2-0", "c2/reply", 1.0),
    ]
    joined = sm.join_turns(calls, ["c2/inspect_items"], ["method", "label"], "class", "model_seconds")
    assert [(j["label"], j["class"], j["model_seconds"], j.get("turns", 1)) for j in joined] == [
        ("t0-0", "c2/get_order_lines", 1.0, 1), ("t0-0", "c2/inspect_items", 5.0, 2),
        ("t0-0", "c2/place_new_order", 1.5, 1), ("t0-0", "c2/inspect_items", 4.0, 1),
        ("t1-0", "c2/inspect_items", 2.5, 1), ("t2-0", "c2/inspect_items", 3.5, 2),
        ("t2-0", "c2/reply", 1.0, 1), ("t2-0", "c2/reply", 1.0, 1),
    ]
    two = joined[1]
    assert (two["prompt_tokens"], two["cached_tokens"], two["completion_tokens"]) == (200, 100, 20)
    assert joined[5]["error"] == "CapReached" and not joined[4]["agreed"]
    data = sm.build(joined, "w", "gpt-4o", "class", "model_seconds", ["2026-12-19"])
    inspect = data["classes"]["c2/inspect_items"]
    assert inspect["calls"] == 3 and inspect["left_out"] == 1 and inspect["turns"] == 4
    assert "turns" not in data["classes"]["c2/reply"]
