"""
Model calls sampled from a calibration, for the Section 7 runs of task 8
and of TPC-C on the OpenAI Agents SDK.

Each model call of a request has a class: which step of the request it is
(task 8: the stage; TPC-C: the turn, named by what the scripted model does
in it). A calibration is a set of real calls of a model, about 100 a class:
their latencies and tokens, the model version that served them, and
whether each answer agreed with what the scripted model answers to the
same request. In an experiment every call is answered by the scripted
model and takes a latency drawn from its class's calibration, with
replacement, by a random number of (seed, request, class, n), where n
counts the request's earlier calls of that class in the run: every method
draws the same latencies for the same request. A call that is not made (a
compute step Dory reuses, an answer from a request cache) draws nothing.

What the benchmarks use:

    load(path)          a calibration file, as a Calibration
    Sampler             draw(request, class): the latency of a call
    answer(), agreement()
                        what a model answered (its tool calls or a text
                        reply), and whether a real answer agrees with the
                        scripted one: exactly, and in its decision (the
                        tool calls and their arguments, observe and bind
                        left out, an expression or a handle reference
                        taken as such)
    http_client(), note(), Exchanges
                        an AsyncOpenAI client's HTTP client that sees every
                        request it sends, its retries and the SDK's copies
                        of the client included: it holds the run to a cap
                        of real calls (Cap), notes each answer's served
                        model (which the SDK's ModelResponse does not keep)
                        and the exchanges it wrote, and writes each request
                        and its answer whole, one JSON line each
                        (Exchanges: the body sent, the body received, the
                        time, the status, the server's timing and rate
                        headers; never the URL or a request header, so no
                        base URL and no key)
    answer_record()     an answer as a call's record keeps it: the tool
                        calls with their arguments, the text
    CachedModel         a model behind a cache of whole requests, one cache
                        a request: Long-OCC + Cache's model, so that a retry
                        whose request is unchanged gets the answer again
                        with no model call, no latency and no cost
    cost()              the dollars of a run's calls, by their classes'
                        mean tokens and the calibration's price

A calibration file (build) is JSON: the workload, the model and the
versions that served it, the dates of the calls, the price a million
tokens (input, cached input, output) and, for each class, its latencies
(the model's own time of each call, seconds), the mean prompt, cached and
completion tokens, and how many calls agreed with the scripted model.
Calls that the client had to retry (a connection error, 429, 5xx) or that
ended in an error are left out of the latencies and counted apart. From
tau-bench/:

    PYTHONPATH=src python -m premise_bench.sampled_model build \\
        results/CALIBRATION/model_calls.jsonl --workload task8-c2 --model gpt-4o \\
        --class-field stage --seconds-field model_seconds --out calibration.json
    PYTHONPATH=src python -m premise_bench.sampled_model show calibration.json

This module imports nothing of either benchmark, and of the SDK only its
Model (and the OpenAI client's own HTTP package), so that agent-tpcc
loads it by its path.
"""

from __future__ import annotations

import argparse
import contextlib
import contextvars
import copy
import dataclasses
import datetime as dt
import enum
import gzip
import hashlib
import json
import math
import os
import random
import statistics
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping

from agents import Model

FORMAT = 1

# GPT-4o's list price, dollars a million tokens (input, cached input, output).
GPT_4O_PRICE = {"input": 2.50, "cached_input": 1.25, "output": 10.00}

# Arguments of a tool call that say what the model reads (views and handles), not what it decides.
VIEW_KEYS = ("observe", "bind")


# ============================================================
# The calibration
# ============================================================

@dataclasses.dataclass(frozen=True)
class ClassCalibration:
    """One class of calls: its latencies and its mean tokens."""

    seconds: tuple[float, ...]
    prompt_tokens: float
    cached_tokens: float
    completion_tokens: float
    calls: int
    agreed: int
    exact: int


@dataclasses.dataclass(frozen=True)
class Calibration:
    workload: str
    model: str
    served_models: tuple[str, ...]
    dates: tuple[str, ...]
    price: Mapping[str, float]
    classes: Mapping[str, ClassCalibration]
    sha256: str
    path: str


def load(path: str | Path) -> Calibration:
    """A calibration file; ValueError when it is not one or a class has no latency."""

    raw = Path(path).read_bytes()
    data = json.loads(raw)
    if data.get("format") != FORMAT:
        raise ValueError(f"{path}: not a calibration file of format {FORMAT}")
    classes: dict[str, ClassCalibration] = {}
    for name, entry in data["classes"].items():
        seconds = tuple(float(s) for s in entry["seconds"])
        if not seconds or any(not math.isfinite(s) or s < 0 for s in seconds):
            raise ValueError(f"{path}: class {name!r} has no latencies, or one that is not a time")
        classes[name] = ClassCalibration(
            seconds=seconds,
            prompt_tokens=float(entry["prompt_tokens"]),
            cached_tokens=float(entry.get("cached_tokens", 0.0)),
            completion_tokens=float(entry["completion_tokens"]),
            calls=int(entry["calls"]),
            agreed=int(entry["agreed"]),
            exact=int(entry["exact"]),
        )
    return Calibration(
        workload=data["workload"],
        model=data["model"],
        served_models=tuple(data.get("served_models", ())),
        dates=tuple(data.get("dates", ())),
        price=dict(data["price_per_million"]),
        classes=classes,
        sha256=hashlib.sha256(raw).hexdigest(),
        path=str(path),
    )


def describe(calibration: Calibration) -> dict[str, Any]:
    """What a run records of the calibration it drew from."""

    return {
        "path": calibration.path,
        "sha256": calibration.sha256,
        "workload": calibration.workload,
        "model": calibration.model,
        "served_models": list(calibration.served_models),
        "dates": list(calibration.dates),
        "classes": {name: len(c.seconds) for name, c in calibration.classes.items()},
    }


class Sampler:
    """
    The latency of each call of a run, drawn from its class's calibration.
    The n-th call of a class in a request (counted from 0 in this process)
    draws by (seed, request, class, n), so a request draws the same
    latencies under every method. Thread-safe.
    """

    def __init__(self, calibration: Calibration, seed: int | str) -> None:
        self.calibration = calibration
        self.seed = seed
        self._counts: Counter[tuple[str, str]] = Counter()
        self._lock = threading.Lock()

    def draw(self, request: str, cls: str) -> tuple[float, int]:
        """The call's latency and n; ValueError for a class the calibration does not have."""

        known = self.calibration.classes.get(cls)
        if known is None:
            raise ValueError(f"the calibration {self.calibration.path} has no class {cls!r}")
        with self._lock:
            n = self._counts[(request, cls)]
            self._counts[(request, cls)] += 1
        # A str seed is hashed with SHA-512: the same draw in every process.
        rng = random.Random(f"{self.seed}/{request}/{cls}/{n}")
        return known.seconds[rng.randrange(len(known.seconds))], n


def cost(calls: Mapping[str, int], calibration: Calibration) -> dict[str, Any]:
    """
    The tokens and dollars of calls (class -> number of calls made), each
    priced at its class's mean tokens and the calibration's price.
    """

    price = calibration.price
    prompt = cached = completion = 0.0
    for cls, n in calls.items():
        known = calibration.classes.get(cls)
        if known is None:
            raise ValueError(f"the calibration {calibration.path} has no class {cls!r}")
        prompt += n * known.prompt_tokens
        cached += n * known.cached_tokens
        completion += n * known.completion_tokens
    dollars = (
        (prompt - cached) * price["input"] + cached * price["cached_input"] + completion * price["output"]
    ) / 1e6
    return {
        "calls": sum(calls.values()),
        "prompt_tokens": round(prompt, 1),
        "cached_tokens": round(cached, 1),
        "completion_tokens": round(completion, 1),
        "dollars": round(dollars, 6),
    }


# ============================================================
# What a model answered, and whether two answers agree
# ============================================================

def _kind(item: Any) -> Any:
    return item.get("type") if isinstance(item, dict) else getattr(item, "type", None)


def _field(item: Any, name: str) -> Any:
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def answer(output: Iterable[Any]) -> dict[str, Any]:
    """A model's answer (ModelResponse.output): its tool calls (name, arguments), or that it replied in text."""

    calls: list[dict[str, Any]] = []
    text = False
    for item in output:
        kind = _kind(item)
        if kind == "function_call":
            arguments = _field(item, "arguments") or "{}"
            try:
                parsed: Any = json.loads(arguments)
            except ValueError:
                parsed = arguments
            calls.append({"name": _field(item, "name"), "arguments": parsed})
        elif kind == "message":
            text = True
    return {"calls": calls, "text": text and not calls}


def _number(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def decision(value: Any) -> Any:
    """A call's arguments as the decision they make: no observe or bind, an expression or a reference as such."""

    if isinstance(value, dict):
        if "$ref" in value:
            return "$ref"
        if "$expr" in value:
            return "$expr"
        return {k: decision(v) for k, v in sorted(value.items()) if k not in VIEW_KEYS}
    if isinstance(value, list):
        return [decision(v) for v in value]
    return _number(value)


def _exact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _exact(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [_exact(v) for v in value]
    return _number(value)


def agreement(real: Mapping[str, Any], scripted: Mapping[str, Any]) -> tuple[bool, bool]:
    """
    (agreed, exact): whether a real answer makes the scripted one's
    decision, and whether it is the same answer. Tool calls are compared as
    a set (the order of parallel calls is not a decision); two text replies
    agree whatever their words.
    """

    if not real["calls"] or not scripted["calls"]:
        same = bool(real["text"]) and bool(scripted["text"]) and not real["calls"] and not scripted["calls"]
        return same, same

    def key(calls: Iterable[Mapping[str, Any]], f: Callable[[Any], Any]) -> list[str]:
        return sorted(json.dumps({"name": c["name"], "arguments": f(c["arguments"])}, sort_keys=True) for c in calls)

    exact = key(real["calls"], _exact) == key(scripted["calls"], _exact)
    agreed = key(real["calls"], decision) == key(scripted["calls"], decision)
    return agreed, exact


# ============================================================
# The served model of each answer
# ============================================================

_noted: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("sampled_model_noted", default=None)


@contextlib.contextmanager
def note(**context: Any) -> Iterator[dict[str, Any]]:
    """
    Where the requests sent inside, through a client made with
    http_client(), note what they did: served_model (the last answer's),
    exchanges (the sequence numbers of the exchanges written). context
    (the request's label, the call's class) goes into each exchange.
    """

    holder: dict[str, Any] = {"context": context}
    token = _noted.set(holder)
    try:
        yield holder
    finally:
        _noted.reset(token)


class CapReached(RuntimeError):
    """A real model call past the cap the run was given."""


class Cap:
    """The most real model calls a process may send (a calibration's approved count); each request sent, a
    retry included, takes one, and one past the limit is refused before it is sent."""

    def __init__(self, limit: int) -> None:
        if limit < 0:
            raise ValueError("a cap is a count of calls, 0 or more")
        self.limit = limit
        self.sent = 0
        self._lock = threading.Lock()

    def take(self) -> None:
        with self._lock:
            if self.sent >= self.limit:
                raise CapReached(f"the run's cap of {self.limit} real model calls is reached")
            self.sent += 1

    @classmethod
    def from_env(cls, name: str) -> "Cap | None":
        """The cap an environment variable gives (a whole number), or None when it is unset."""

        value = os.environ.get(name, "").strip()
        if not value:
            return None
        try:
            return cls(int(value))
        except ValueError:
            raise SystemExit(f"{name}={value!r}: a whole number of model calls")


# The response headers an exchange keeps: the server's own time, its region, request IDs, the rate left.
KEPT_HEADERS = (
    "openai-processing-ms", "x-ms-region", "x-request-id", "apim-request-id", "x-ratelimit-remaining-requests",
    "x-ratelimit-remaining-tokens", "x-ratelimit-limit-requests", "x-ratelimit-limit-tokens", "date",
)


class Exchanges:
    """
    Every request a client made with http_client() sends, and what came
    back, one JSON line each, in the order they ended (gzip when the path
    ends in .gz): seq, the note()'s context (request, the call's class),
    started_at (UNIX time), seconds, connect_seconds (of them, the time
    to open the connection, 0 on one already open), request_body, then status,
    headers (KEPT_HEADERS) and response_body, or error and detail.
    Thread-safe; close() when the run ends.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        opener = gzip.open if self.path.suffix == ".gz" else open
        self._file = opener(self.path, "at", encoding="utf-8")
        self._lock = threading.Lock()
        self._seq = 0

    def next(self) -> int:
        with self._lock:
            self._seq += 1
            return self._seq

    def write(self, line: Mapping[str, Any]) -> None:
        text = json.dumps(line, default=str) + "\n"
        with self._lock:
            self._file.write(text)
            self._file.flush()

    def close(self) -> None:
        with self._lock:
            self._file.close()


def _http() -> Any:
    """The HTTP package the installed OpenAI client is built on: httpx (openai 1 and 2), or httpx2 (openai 3)."""

    from openai import _base_client

    return getattr(_base_client, "httpx2", None) or _base_client.httpx


def _body(content: bytes) -> Any:
    try:
        return json.loads(content)
    except ValueError:
        return content.decode("utf-8", "replace")


class Connecting:
    """
    The time a request spends opening its connection (name lookup, TCP,
    TLS), from the HTTP package's trace events: from the first one of the
    connection to the last; 0 on a connection already open.
    """

    def __init__(self) -> None:
        self._began: float | None = None
        self._ended: float | None = None

    async def __call__(self, name: str, info: Any) -> None:
        if name.startswith(("connection.connect_tcp.", "connection.start_tls.")):
            self._ended = time.perf_counter()
            if self._began is None:
                self._began = self._ended

    def seconds(self) -> float:
        return 0.0 if self._began is None or self._ended is None else round(self._ended - self._began, 6)

    def add_to(self, holder: dict[str, Any] | None) -> None:
        if holder is not None:
            holder["connect_seconds"] = round(holder.get("connect_seconds", 0.0) + self.seconds(), 6)


class Recorder:
    """
    http_client()'s transport: the cap, the note and the exchange of each
    request, around the real one (an async transport of the package the
    OpenAI client is built on, which only calls handle_async_request and
    aclose).
    """

    def __init__(self, inner: Any, cap: Cap | None, exchanges: Exchanges | None) -> None:
        self.inner = inner
        self.cap = cap
        self.exchanges = exchanges
        self._not_read = _http().RequestNotRead

    async def __aenter__(self) -> "Recorder":
        await self.inner.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.inner.__aexit__(*exc)

    async def handle_async_request(self, request: Any) -> Any:
        if self.cap is not None:
            self.cap.take()
        holder = _noted.get()
        connecting = Connecting()
        request.extensions = {**request.extensions, "trace": connecting}
        line: dict[str, Any] = {}
        if self.exchanges is not None:
            line = {"seq": self.exchanges.next(), **(holder or {}).get("context", {}), "started_at": time.time()}
            try:
                line["request_body"] = _body(request.content)
            except self._not_read:
                line["request_body"] = None
        started = time.perf_counter()
        try:
            response = await self.inner.handle_async_request(request)
            await response.aread()
        except BaseException as e:
            connecting.add_to(holder)
            if self.exchanges is not None:
                line.update(seconds=round(time.perf_counter() - started, 6),
                            connect_seconds=connecting.seconds(), error=type(e).__name__,
                            detail=str(e)[:1000])
                self.exchanges.write(line)
                if holder is not None:
                    holder.setdefault("exchanges", []).append(line["seq"])
            raise
        connecting.add_to(holder)
        body = _body(response.content)
        if holder is not None:
            served = body.get("model") if isinstance(body, dict) else None
            if served:
                holder["served_model"] = served
        if self.exchanges is not None:
            line.update(
                seconds=round(time.perf_counter() - started, 6), connect_seconds=connecting.seconds(),
                status=response.status_code,
                headers={k: response.headers[k] for k in KEPT_HEADERS if k in response.headers}, response_body=body,
            )
            self.exchanges.write(line)
            if holder is not None:
                holder.setdefault("exchanges", []).append(line["seq"])
        return response

    async def aclose(self) -> None:
        await self.inner.aclose()


def http_client(cap: Cap | None = None, exchanges: Exchanges | None = None, **kwargs: Any) -> Any:
    """
    An HTTP client for AsyncOpenAI(http_client=...): the OpenAI client's
    default one, its requests through a Recorder (cap, note, exchanges).
    The SDK's copies of the client (with_options) keep it, so every
    request passes. kwargs go to the client (trust_env=False, say).
    """

    from openai import DefaultAsyncHttpxClient

    return DefaultAsyncHttpxClient(transport=Recorder(_http().AsyncHTTPTransport(), cap, exchanges), **kwargs)


def answer_record(output: Iterable[Any]) -> dict[str, Any]:
    """An answer (ModelResponse.output) as a call's record keeps it: its tool calls with their arguments, its text."""

    calls: list[dict[str, Any]] = []
    texts: list[str] = []
    for item in output:
        kind = _kind(item)
        if kind == "function_call":
            arguments = _field(item, "arguments") or "{}"
            try:
                parsed: Any = json.loads(arguments)
            except ValueError:
                parsed = arguments
            calls.append({"name": _field(item, "name"), "arguments": parsed})
        elif kind == "message":
            for part in _field(item, "content") or []:
                text = _field(part, "text")
                if text:
                    texts.append(text)
    return {"calls": calls, "text": "\n".join(texts) if texts else None}


def usage_of(response: Any) -> dict[str, int]:
    """A ModelResponse's tokens: prompt, cached prompt and completion."""

    usage = getattr(response, "usage", None)
    details = getattr(usage, "input_tokens_details", None)
    return {
        "prompt_tokens": int(getattr(usage, "input_tokens", 0) or 0),
        "cached_tokens": int(getattr(details, "cached_tokens", 0) or 0),
        "completion_tokens": int(getattr(usage, "output_tokens", 0) or 0),
    }


# ============================================================
# Long-OCC + Cache: a cache of whole requests, one a request
# ============================================================

def _plain(value: Any) -> Any:
    """A model request's parts as JSON: tools by what the model is told, no object addresses."""

    if hasattr(value, "params_json_schema") and hasattr(value, "name"):
        return {
            "tool": value.name,
            "description": getattr(value, "description", None),
            "parameters": value.params_json_schema,
            "strict": getattr(value, "strict_json_schema", None),
        }
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    return f"<{type(value).__module__}.{type(value).__qualname__}>"


def request_digest(args: tuple[Any, ...], kwargs: Mapping[str, Any]) -> str:
    """The digest of a whole model request: instructions, conversation, settings, tools, output type."""

    text = json.dumps({"args": list(args), "kwargs": dict(kwargs)}, sort_keys=True, default=_plain)
    return hashlib.sha256(text.encode()).hexdigest()


class CachedModel(Model):
    """
    A model behind a cache of whole requests (request_digest: the
    instructions, the conversation, the settings and the tools), one cache
    a request (request(): its key, None for no cache). A request sent again
    gets the answer it got before, without a model call: a retry of a long
    transaction whose model requests are unchanged makes no call until the
    first request that changed. on_hit(request, args, kwargs) is told of
    each hit.
    """

    def __init__(
        self,
        inner: Model,
        request: Callable[[], str | None],
        on_hit: Callable[[str, tuple[Any, ...], Mapping[str, Any]], None] | None = None,
    ) -> None:
        self.inner = inner
        self.model = getattr(inner, "model", None)
        self.request = request
        self.on_hit = on_hit
        self._cache: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    async def get_response(self, *args: Any, **kwargs: Any) -> Any:
        request = self.request()
        if request is None:
            return await self.inner.get_response(*args, **kwargs)
        key = request_digest(args, kwargs)
        with self._lock:
            found = self._cache.get(request, {}).get(key)
            if found is not None:
                self.hits += 1
        if found is not None:
            if self.on_hit is not None:
                self.on_hit(request, args, kwargs)
            return copy.deepcopy(found)
        response = await self.inner.get_response(*args, **kwargs)
        with self._lock:
            self.misses += 1
            self._cache.setdefault(request, {})[key] = copy.deepcopy(response)
        return response

    def forget(self, request: str) -> None:
        """Drops a request's cache (its run has ended)."""

        with self._lock:
            self._cache.pop(request, None)

    def stream_response(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("the benchmarks do not stream")


# ============================================================
# Building a calibration file from recorded calls
# ============================================================

def read_calls(paths: Iterable[str | Path]) -> list[dict[str, Any]]:
    """The recorded calls: JSON lines, one call a line."""

    calls: list[dict[str, Any]] = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    calls.append(json.loads(line))
    return calls


def join_turns(
    calls: Iterable[Mapping[str, Any]],
    classes: Iterable[str],
    group_fields: Iterable[str],
    class_field: str,
    seconds_field: str,
) -> list[dict[str, Any]]:
    """
    The calls with each run of consecutive calls of one of classes, in one
    group (one request: group_fields, such as method and label), joined into
    one: the scripted model makes that step in one turn where the real model
    took several (TPC-C's dory-c2 inspection: the mock asks for every item's
    two tools at once, gpt-4o for one tool's calls a turn). The joined
    call's seconds and tokens are the sums, agreed and exact hold if they
    hold for every part, an error or a retry of a part is the joined call's,
    and turns says how many calls it joins.
    """

    joined: list[dict[str, Any]] = []
    classes = set(classes)
    group_fields = tuple(group_fields)

    def group(call: Mapping[str, Any]) -> tuple[Any, ...]:
        return tuple(call.get(f) for f in group_fields)

    for call in calls:
        last = joined[-1] if joined else None
        if (
            last is not None and call.get(class_field) in classes
            and last.get(class_field) == call.get(class_field) and group(last) == group(call)
        ):
            for name in (seconds_field, "prompt_tokens", "cached_tokens", "completion_tokens"):
                if name in call or name in last:
                    last[name] = round(float(last.get(name) or 0) + float(call.get(name) or 0), 6)
            last["agreed"] = bool(last.get("agreed")) and bool(call.get("agreed"))
            last["exact"] = bool(last.get("exact")) and bool(call.get("exact"))
            last["error"] = last.get("error") or call.get("error")
            last["retries"] = (last.get("retries") or 0) + (call.get("retries") or 0)
            last["turns"] = last.get("turns", 1) + 1
            continue
        joined.append(dict(call))
    return joined


def build(
    calls: Iterable[Mapping[str, Any]],
    workload: str,
    model: str,
    class_field: str,
    seconds_field: str,
    dates: Iterable[str],
    price: Mapping[str, float] = GPT_4O_PRICE,
    classes: Iterable[str] | None = None,
) -> dict[str, Any]:
    """
    A calibration from recorded calls: each call's class (class_field), its
    latency (seconds_field), prompt_tokens, cached_tokens,
    completion_tokens, served_model, agreed and exact. A call with an
    error or a retry is counted apart and not sampled. classes, when
    given, are the classes there must be, in their order.
    """

    by_class: dict[str, list[Mapping[str, Any]]] = {}
    left_out: Counter[str] = Counter()
    served: set[str] = set()
    for call in calls:
        cls = call.get(class_field)
        if cls is None:
            raise ValueError(f"a call without {class_field!r}: {dict(call)}")
        if call.get("error") or call.get("retries"):
            left_out[str(cls)] += 1
            continue
        if call.get("served_model"):
            served.add(str(call["served_model"]))
        by_class.setdefault(str(cls), []).append(call)
    order = list(classes) if classes is not None else sorted(by_class)
    missing = [c for c in order if c not in by_class]
    if missing:
        raise ValueError(f"no usable call of the classes {missing}")
    extra = sorted(set(by_class) - set(order))
    if extra:
        raise ValueError(f"calls of classes not asked for: {extra}")
    entries: dict[str, Any] = {}
    for cls in order:
        made = by_class[cls]
        seconds = [round(float(c[seconds_field]), 6) for c in made]

        def mean(name: str) -> float:
            return round(statistics.fmean(float(c.get(name) or 0) for c in made), 3)

        disagreed = [c for c in made if not c.get("agreed")]
        entries[cls] = {
            "calls": len(made),
            "left_out": left_out.get(cls, 0),
            "seconds": seconds,
            "mean_seconds": round(statistics.fmean(seconds), 6),
            "p95_seconds": round(sorted(seconds)[max(0, math.ceil(0.95 * len(seconds)) - 1)], 6),
            "prompt_tokens": mean("prompt_tokens"),
            "cached_tokens": mean("cached_tokens"),
            "completion_tokens": mean("completion_tokens"),
            "agreed": sum(1 for c in made if c.get("agreed")),
            "exact": sum(1 for c in made if c.get("exact")),
            # The real calls behind them, where join_turns joined some.
            **({"turns": sum(c.get("turns", 1) for c in made)} if any("turns" in c for c in made) else {}),
            # Where to look first when a class disagrees.
            "disagreed": [
                {k: c[k] for k in ("request_id", "run_id", "label") if k in c} for c in disagreed[:10]
            ],
        }
    return {
        "format": FORMAT,
        "workload": workload,
        "model": model,
        "served_models": sorted(served),
        "dates": sorted(set(dates)),
        "price_per_million": dict(price),
        "class_field": class_field,
        "seconds_field": seconds_field,
        "classes": entries,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build", help="a calibration file from recorded calls (JSON lines)")
    make.add_argument("calls", nargs="+", type=Path)
    make.add_argument("--workload", required=True)
    make.add_argument("--model", required=True, help="the model's name, as the experiments will report it")
    make.add_argument("--class-field", required=True)
    make.add_argument("--seconds-field", required=True)
    make.add_argument("--classes", help="comma-separated: the classes there must be, in their order")
    make.add_argument("--date", action="append",
                      help="a date of the calls, YYYY-MM-DD (repeatable; default: today, UTC)")
    make.add_argument("--price", default=",".join(str(GPT_4O_PRICE[k]) for k in ("input", "cached_input", "output")),
                      help="dollars a million tokens: INPUT,CACHED_INPUT,OUTPUT (default: GPT-4o's list price)")
    make.add_argument("--join", help="comma-separated classes whose consecutive calls in one request are one "
                      "sample, their seconds and tokens summed (join_turns)")
    make.add_argument("--group-field", default="method,label",
                      help="comma-separated fields that tell one request's calls, for --join (default method,label)")
    make.add_argument("--out", type=Path, required=True)
    show = sub.add_parser("show", help="a calibration's classes")
    show.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    if args.command == "build":
        try:
            values = [float(p) for p in args.price.split(",")]
        except ValueError:
            parser.error("--price: three numbers")
        if len(values) != 3:
            parser.error("--price: three numbers")
        calls = read_calls(args.calls)
        if args.join:
            calls = join_turns(calls, args.join.split(","), args.group_field.split(","),
                               args.class_field, args.seconds_field)
        data = build(
            calls, args.workload, args.model, args.class_field, args.seconds_field,
            args.date or [dt.datetime.now(dt.timezone.utc).date().isoformat()],
            dict(zip(("input", "cached_input", "output"), values)),
            args.classes.split(",") if args.classes else None,
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        load(args.out)  # it reads back
        print(f"{args.out}: {sum(c['calls'] for c in data['classes'].values())} calls in {len(data['classes'])} classes")
        return
    calibration = load(args.path)
    raw = json.loads(args.path.read_text(encoding="utf-8"))["classes"]
    print(f"{calibration.workload}, {calibration.model} {list(calibration.served_models)}, {list(calibration.dates)}")
    print(f"{'class':24} {'calls':>5} {'mean s':>7} {'p95 s':>7} {'prompt':>7} {'cached':>7} {'out':>5} {'agreed':>6}")
    for name, c in calibration.classes.items():
        print(f"{name:24} {c.calls:5d} {statistics.fmean(c.seconds):7.3f} {raw[name]['p95_seconds']:7.3f} "
              f"{c.prompt_tokens:7.0f} {c.cached_tokens:7.0f} {c.completion_tokens:5.0f} {c.agreed:6d}")


if __name__ == "__main__":
    main()
