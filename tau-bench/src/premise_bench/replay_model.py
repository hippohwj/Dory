"""
The LLM replay: answers replayed from real calls, for the Section 7
runs of task 8 and of TPC-C on the OpenAI Agents SDK.

sampled_model draws only a call's latency from a calibration of real calls
and lets the scripted model answer. Here a call draws one real call of its
class and takes both from it: its latency and its answer, the real model's
own tool calls with their arguments, or its own text, with the values of
the request it answered put in place by the values of the request now (the
customer, the dates, the order, its items). The form of the answer (which
tools, how many turns, the observe and bind the model wrote, its wording)
stays the real model's.

A replay file (build) holds, by class, one sample a real call: its latency
(the model's own time) and tokens, what the real model answered, what the
scripted model answers to the same conversation (task 8), the
conversation's skeleton (the tools of each earlier turn and what decides
the answer: a booking's outcome, the search's facts, an order's status)
and the facts of its request (task 8: the customer, the companion, the
dates, the certificate, the handles; TPC-C: the customer, the latest order,
its distinct items with their quantities, the new order's lines).

A call draws among the samples of its class whose conversation had the same
skeleton (task 8: and whose scripted answer had the form of the scripted
answer now; TPC-C: with as many items as the request has now, else the
nearest number, more before fewer), by a random number of (seed, request,
class, n) as sampled_model.Sampler draws: n counts the request's earlier
calls of that class in the process, so a request draws the same calls under
every method. When every sample is eligible (task 8's runs without a
conflict that changes a decision) the draw is the latency Sampler draws from
the calibration built from the same calls. No eligible sample: the scripted
model answers, with a latency drawn from the whole class (recorded as
replay "scripted").

How the request's values are put in:

    task 8   a tool call's argument that equals the scripted answer's at the
             same place (in the sample's conversation) becomes the scripted
             answer's there now; any other string has the request's facts
             put in, as the text does. The text: the customer's and the
             companion's names, their dates of birth, the user ID, the
             date asked for (ISO and spelled out), the earlier trip's date,
             the certificate, the reservation, the handles.
    TPC-C    items go by their place among the order's distinct items (the
             first 15): the sample's k-th item becomes the request's k-th.
             A call or a new order's line about an item past the request's
             items is left out; with more items now, the sample's last
             item's calls and line are repeated for each further item. A
             quantity equal to the sample's line's (capped to 1-10) becomes
             the request's line's; a warehouse the customer's home or one of
             the alternatives becomes the request's. The samples are of one
             warehouse, whose stock row was the only one a tool showed, so
             each line is supplied from home; in a run on more warehouses
             (TPCC.warehouses) the alternatives a call asks about are as far
             after the customer's home as the sample's were, and a line's
             supplier is the healthiest of the stock rows shown for its item,
             as the instructions say and the mock does. The text: the new
             order's lines go by their place too (a numbered block of the
             reply each: left out, or the last repeated and renumbered),
             then the customer, district, warehouse, order IDs, totals,
             names, prices and handles; a short number is put in only after
             its label (Quantity, District...). Numbers the model computed
             itself (a subtotal) stay as it wrote them.

This module imports nothing of either benchmark; agent-tpcc loads it by its
path, as it does sampled_model. From tau-bench/:

    PYTHONPATH=src python -m premise_bench.replay_model build task8 \\
        results/eval-calibration-gpt-4o/task8.calls.jsonl --out results/eval-calibration-gpt-4o/task8-replay.json
    PYTHONPATH=src python -m premise_bench.replay_model build tpcc \\
        ../agent-tpcc/results/eval-calibration-gpt-4o/tpcc-raw.calls.jsonl \\
        ../agent-tpcc/results/eval-calibration-gpt-4o/tpcc-c2.calls.jsonl \\
        --out ../agent-tpcc/results/eval-calibration-gpt-4o/tpcc-replay.json
    PYTHONPATH=src python -m premise_bench.replay_model show FILE

Each calls file needs its exchanges beside it (NAME.exchanges.jsonl.gz: the
conversations), and the requests' outcomes (task8.requests.jsonl, or the
TPC-C NAME.records.jsonl): the calls of a request that did not end well are
left out, as are calls with an error or a retry.
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import datetime as dt
import gzip
import hashlib
import importlib.util
import json
import math
import random
import re
import statistics
import sys
import threading
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


def _load_sampled_model() -> Any:
    try:
        from premise_bench import sampled_model  # type: ignore[import-not-found]

        return sampled_model
    except ImportError:  # loaded by its path (agent-tpcc): its sibling, the one copy agent-tpcc has
        if "tpcc_sampled_model" in sys.modules:
            return sys.modules["tpcc_sampled_model"]
        spec = importlib.util.spec_from_file_location("tpcc_sampled_model", Path(__file__).with_name("sampled_model.py"))
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module


sm = _load_sampled_model()

FORMAT = "replay-1"


# ============================================================
# Conversations
# ============================================================

def _loads(text: Any) -> Any:
    if not isinstance(text, str):
        return text
    try:
        return json.loads(text)
    except ValueError:
        return text


def _get(item: Any, name: str) -> Any:
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def _content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(_get(part, "text") or "") for part in content)
    return ""


def conversation_of_messages(messages: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """A chat completions request's conversation: its last user message and its turns of tool calls with their results."""

    user = ""
    turns: list[list[dict[str, Any]]] = []
    calls: dict[str, dict[str, Any]] = {}
    for m in messages:
        role = m.get("role")
        if role == "user":
            user = _content(m.get("content"))
        elif role == "assistant" and m.get("tool_calls"):
            turn = []
            for c in m["tool_calls"]:
                call = {"name": c["function"]["name"], "arguments": _loads(c["function"]["arguments"]), "result": None}
                calls[c["id"]] = call
                turn.append(call)
            turns.append(turn)
        elif role == "tool" and m.get("tool_call_id") in calls:
            calls[m["tool_call_id"]]["result"] = _loads(m.get("content"))
    return {"user": user, "turns": turns}


def conversation_of_items(items: Any) -> dict[str, Any]:
    """The SDK's model input (a list of items, or the user's text): the same as conversation_of_messages."""

    if isinstance(items, str):
        return {"user": items, "turns": []}
    user = ""
    turns: list[list[dict[str, Any]]] = []
    calls: dict[str, dict[str, Any]] = {}
    previous = None
    for item in items or []:
        kind = _get(item, "type")
        if kind == "function_call":
            call = {"name": _get(item, "name"), "arguments": _loads(_get(item, "arguments") or "{}"), "result": None}
            calls[str(_get(item, "call_id"))] = call
            if previous != "function_call" or not turns:
                turns.append([])
            turns[-1].append(call)
        elif kind == "function_call_output":
            call_id = str(_get(item, "call_id"))
            if call_id in calls:
                calls[call_id]["result"] = _loads(_get(item, "output"))
        elif _get(item, "role") == "user":
            user = _content(_get(item, "content"))
        previous = kind
    return {"user": user, "turns": turns}


def _turn_names(turn: Sequence[Mapping[str, Any]]) -> list[str]:
    return sorted({str(c["name"]) for c in turn})


# ============================================================
# Putting values in
# ============================================================

def _canon(value: Any) -> str:
    def plain(v: Any) -> Any:
        if isinstance(v, float) and v.is_integer():
            return int(v)
        if isinstance(v, dict):
            return {k: plain(x) for k, x in v.items()}
        if isinstance(v, list):
            return [plain(x) for x in v]
        return v

    return json.dumps(plain(value), sort_keys=True)


def _same(a: Any, b: Any) -> bool:
    return _canon(a) == _canon(b)


_WORD = r"(?<![\w])(?<!\d[.,])"
_END = r"(?![\w])(?![.,]\d)"


def substitute(text: str, pairs: Iterable[tuple[str, str]],
               labeled: Iterable[tuple[str, str, str]] = ()) -> str:
    """
    text with each pair's old value put as its new one where it stands as a
    whole word, all in one pass (the longest first, so nothing is replaced
    twice). An old value with two different new ones is left as it is.
    labeled: (label pattern, old, new) for values too short to look for
    alone (a district, a quantity): put in only within a few characters
    after their label, before the plain pairs.
    """

    for label, old, new in labeled:
        if old == new or not old:
            continue
        pattern = re.compile(rf"((?:{label})[^\d\n]{{0,16}}){re.escape(old)}{_END}", re.IGNORECASE)
        text = pattern.sub(lambda m, new=new: m.group(1) + new, text)
    # A pair whose value is the same in both requests stays in: it keeps a word that one request
    # shares between two of its values (the customer's and the companion's last name) as it is.
    mapping: dict[str, str] = {}
    clash: set[str] = set()
    for old, new in pairs:
        if not old:
            continue
        if old in mapping and mapping[old] != new:
            clash.add(old)
        mapping.setdefault(old, new)
    for old in clash:
        mapping.pop(old, None)
    if all(old == new for old, new in mapping.items()):
        return text
    pattern = re.compile(_WORD + "(" + "|".join(re.escape(o) for o in sorted(mapping, key=len, reverse=True)) + ")" + _END)
    return pattern.sub(lambda m: mapping[m.group(1)], text)


def _strings(value: Any, rest: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return rest(value)
    if isinstance(value, dict):
        return {k: _strings(v, rest) for k, v in value.items()}
    if isinstance(value, list):
        return [_strings(v, rest) for v in value]
    return value


def follow(real: Any, old: Any, new: Any, rest: Callable[[str], str]) -> Any:
    """
    real with every part that equals old's part at the same place replaced
    by new's part there; a string that is not replaced has rest applied.
    """

    if _same(real, old):
        return copy.deepcopy(new)
    if isinstance(real, dict) and isinstance(old, dict) and isinstance(new, dict):
        return {k: follow(v, old[k], new[k], rest) if k in old and k in new else _strings(v, rest) for k, v in real.items()}
    if isinstance(real, list) and isinstance(old, list) and isinstance(new, list) and len(real) == len(old) == len(new):
        return [follow(r, o, n, rest) for r, o, n in zip(real, old, new)]
    return _strings(real, rest)


def _occurrences(calls: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    found: dict[str, list[Mapping[str, Any]]] = {}
    for c in calls:
        found.setdefault(str(c["name"]), []).append(c)
    return found


def follow_calls(real: Sequence[Mapping[str, Any]], old: Sequence[Mapping[str, Any]],
                 new: Sequence[Mapping[str, Any]], rest: Callable[[str], str]) -> list[dict[str, Any]]:
    """The real calls, each followed (follow) against the old and new call of its name and place among that name's calls."""

    olds, news = _occurrences(old), _occurrences(new)
    seen: Counter[str] = Counter()
    out = []
    for c in real:
        name = str(c["name"])
        k = seen[name]
        seen[name] += 1
        o = olds.get(name, [])
        n = news.get(name, [])
        if k < len(o) and k < len(n):
            arguments = follow(c["arguments"], o[k]["arguments"], n[k]["arguments"], rest)
        else:
            arguments = _strings(c["arguments"], rest)
        out.append({"name": name, "arguments": arguments})
    return out


def shape(value: Any) -> Any:
    """A value's form: its keys and list lengths, a scalar's type."""

    if isinstance(value, dict):
        return {k: shape(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [shape(v) for v in value]
    if isinstance(value, bool) or value is None:
        return repr(value) if isinstance(value, bool) else "null"
    if isinstance(value, (int, float)):
        return "number"
    return "string"


def answer_shape(answer: Mapping[str, Any]) -> Any:
    return {"calls": [[c["name"], shape(c["arguments"])] for c in answer.get("calls") or []],
            "text": bool(answer.get("text")) and not answer.get("calls")}


def date_forms(iso: str) -> list[str]:
    """An ISO date as a reply may write it."""

    try:
        d = dt.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return [iso]
    return [iso, f"{d:%B} {d.day}, {d.year}", f"{d:%B} {d.day}", f"{d:%b} {d.day}, {d.year}", f"{d:%b} {d.day}",
            f"{d.month}/{d.day}/{d.year}", f"{d:%m}/{d:%d}/{d.year}", f"{d.day} {d:%B} {d.year}"]


def _money_forms(value: str) -> list[str]:
    try:
        number = float(value)
    except ValueError:
        return [value]
    forms = [value]
    if abs(number) >= 1000 and "." in value:
        forms.append(f"{number:,.{len(value.split('.')[1])}f}")
    return forms


def _pairs_of(old: Any, new: Any) -> list[tuple[str, str]]:
    """Text pairs of two scalars: as written, and a number of 1000 or more with commas."""

    if old is None or new is None or isinstance(old, (dict, list, bool)) or isinstance(new, (dict, list, bool)):
        return []
    o, n = _number_text(old), _number_text(new)
    pairs = list(zip(_money_forms(o), _money_forms(n)))
    return pairs if len(_money_forms(o)) == len(_money_forms(n)) else [(o, n)]


def _number_text(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _refs(value: Any) -> list[str]:
    """The handle IDs ({"$ref": ...}) a value holds, in order."""

    found: list[str] = []
    if isinstance(value, dict):
        if isinstance(value.get("$ref"), str):
            found.append(value["$ref"])
        for v in value.values():
            found += _refs(v)
    elif isinstance(value, list):
        for v in value:
            found += _refs(v)
    return found


# ============================================================
# Task 8
# ============================================================

_MONTH_DATE = re.compile(r"\bon ([A-Z][a-z]+ \d{1,2}, \d{4})")


def _iso(text: str) -> str | None:
    for form in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return dt.datetime.strptime(text, form).date().isoformat()
        except ValueError:
            continue
    return None


class Task8:
    """Task 8's five calls (lookup_user, pick_history, search_params, confirm_booking, final_response)."""

    name = "task8"
    needs_scripted = True

    @staticmethod
    def facts(conversation: Mapping[str, Any]) -> dict[str, Any]:
        user = conversation.get("user") or ""
        f: dict[str, Any] = {}
        if m := re.search(r"My user ID is (\S+?)\.(?:\s|$)", user):
            f["user_id"] = m.group(1)
        if (m := _MONTH_DATE.search(user)) and (iso := _iso(m.group(1))):
            f["date"] = iso
        if m := re.search(r"\bAdd (\S+) (\S+?), DOB (\d{4}-\d\d-\d\d)", user):
            f["companion"] = {"first_name": m.group(1), "last_name": m.group(2), "dob": m.group(3)}
        if m := re.search(r"Up to \$(\d+(?:\.\d+)?)", user):
            f["budget"] = m.group(1)
        handles: list[str] = []
        for turn in conversation.get("turns") or []:
            for call in turn:
                result = call.get("result")
                if call["name"] == "get_user_details" and isinstance(result, dict):
                    name = result.get("name") or {}
                    f["customer"] = {"first_name": name.get("first_name"), "last_name": name.get("last_name"),
                                     "dob": result.get("dob")}
                    certificates = [p.get("id") for p in (result.get("payment_methods") or {}).values()
                                    if isinstance(p, dict) and p.get("source") == "certificate"]
                    if certificates:
                        f["certificate"] = certificates[0]
                    if result.get("reservations"):
                        f["reservation"] = result["reservations"][0]
                elif call["name"] == "get_reservation_details" and isinstance(result, dict):
                    flights = result.get("flights") or [{}]
                    f["earlier_date"] = flights[0].get("date")
                    f["flight_number"] = flights[0].get("flight_number")
                    f["origin"], f["destination"] = result.get("origin"), result.get("destination")
                handles += _refs(result)
        f["handles"] = handles
        return f

    @staticmethod
    def skeleton(conversation: Mapping[str, Any]) -> Any:
        """The tools of each turn, and every true or false their results hold (the search's facts, a booking's outcome)."""

        def flags(value: Any, path: str = "") -> list[str]:
            if isinstance(value, bool):
                return [f"{path}={value}"]
            if isinstance(value, dict):
                out = [f"{path}.error"] if "error" in value else []
                for k, v in sorted(value.items()):
                    out += flags(v, f"{path}.{k}")
                return out
            if isinstance(value, list):
                return [x for i, v in enumerate(value) for x in flags(v, f"{path}[{i}]")]
            return []

        return [[_turn_names(turn), [x for call in turn for x in flags(call.get("result"))]]
                for turn in conversation.get("turns") or []]

    @staticmethod
    def count(facts: Mapping[str, Any], cls: str) -> int | None:
        return None

    @staticmethod
    def text_pairs(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        for key in ("user_id", "certificate", "reservation", "flight_number", "origin", "destination"):
            if old.get(key) and new.get(key):
                pairs.append((str(old[key]), str(new[key])))
        for key in ("date", "earlier_date"):
            if old.get(key) and new.get(key):
                pairs += list(zip(date_forms(old[key]), date_forms(new[key])))
        if old.get("budget") and new.get("budget"):
            pairs += [("$" + old["budget"], "$" + new["budget"]), (old["budget"], new["budget"])]
        for who in ("customer", "companion"):
            o, n = old.get(who) or {}, new.get(who) or {}
            if o.get("first_name") and n.get("first_name"):
                pairs.append((f"{o['first_name']} {o.get('last_name')}", f"{n['first_name']} {n.get('last_name')}"))
                pairs.append((o["first_name"], n["first_name"]))
            if o.get("last_name") and n.get("last_name"):
                pairs.append((o["last_name"], n["last_name"]))
            if o.get("dob") and n.get("dob"):
                pairs.append((o["dob"], n["dob"]))
        pairs += list(zip(old.get("handles") or [], new.get("handles") or []))
        return pairs

    @classmethod
    def eligible(cls, sample: Mapping[str, Any], scripted: Mapping[str, Any] | None) -> bool:
        if scripted is None:
            return False
        key = sample.get("shape_key") or _canon(answer_shape(sample.get("scripted") or sample["answer"]))
        return key == _canon(answer_shape(scripted))

    @classmethod
    def answer(cls, sample: Mapping[str, Any], facts: Mapping[str, Any],
               scripted: Mapping[str, Any] | None) -> dict[str, Any]:
        pairs = cls.text_pairs(sample["facts"], facts)

        def rest(text: str) -> str:
            return substitute(text, pairs)

        real = sample["answer"]
        if real.get("calls"):
            old = (sample["scripted"] or real)["calls"]
            new = (scripted or {}).get("calls") or []
            return {"calls": follow_calls(real["calls"], old, new, rest), "text": None}
        return {"calls": [], "text": rest(real.get("text") or "")}


# ============================================================
# TPC-C
# ============================================================

ITEM_TOOLS = ("get_item_details", "find_alternative_warehouses")


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clamp(value: Any) -> int | None:
    number = _int(value)
    return None if number is None else max(1, min(10, number))


class TPCC:
    """agent-tpcc's five turns, with his tools (nocc, postgres, ...) and with dory-c2's (classes c2/...)."""

    name = "tpcc"
    needs_scripted = False
    # The run's number of warehouses (tpcc_agents sets it): with one, the samples' own, nothing below asks about it.
    warehouses = 1

    @staticmethod
    def facts(conversation: Mapping[str, Any]) -> dict[str, Any]:
        user = conversation.get("user") or ""
        f: dict[str, Any] = {}
        if m := re.search(r"Customer (\d+)\s*\(Warehouse (\d+), District (\d+)\)", user):
            f["customer_id"], f["warehouse_id"], f["district_id"] = (int(g) for g in m.groups())
        for turn in conversation.get("turns") or []:
            for call in turn:
                result = call.get("result")
                name = call["name"]
                if name == "get_latest_order" and isinstance(result, dict):
                    order = result.get("order", result) if "order" in result else result
                    f["latest"] = None if order is None else order.get("order_id")
                    f["home"] = None if order is None else _int(order.get("warehouse_id"))
                    f["order_found"] = order is not None
                elif name == "get_order_lines" and "items" not in f:
                    lines = result.get("lines") if isinstance(result, dict) else result
                    if isinstance(lines, list):
                        items: list[int] = []
                        quantity: dict[str, Any] = {}
                        for line in lines:
                            item = _int(line.get("item_id")) if isinstance(line, dict) else None
                            if item is not None and item not in items:
                                items.append(item)
                                quantity[str(item)] = line.get("quantity")
                        f["items"] = items[:15]
                        f["quantity"] = quantity
                elif name == "find_alternative_warehouses":
                    arguments = call.get("arguments") or {}
                    if not isinstance(arguments, dict):
                        continue
                    if "others" not in f and isinstance(arguments.get("warehouse_ids"), list):
                        f["others"] = [_int(w) for w in arguments["warehouse_ids"]]
                    if TPCC.warehouses > 1:
                        rows = result.get("warehouses") if isinstance(result, dict) else result
                        rows = rows if isinstance(rows, list) else []
                        rows = [r for r in rows if isinstance(r, dict) and _int(r.get("warehouse_id"))]
                        if rows:
                            f.setdefault("supplier", {})[str(_int(arguments.get("item_id")))] = _int(
                                max(rows, key=TPCC._health)["warehouse_id"])
                elif name == "place_new_order" and isinstance(result, dict):
                    f["placed"] = {k: v for k, v in result.items() if k != "order_lines"}
                    if isinstance(result.get("order_lines"), list):
                        f["placed"]["order_lines"] = [
                            {k: line.get(k) for k in TPCC.LINE_KEYS} for line in result["order_lines"] if isinstance(line, dict)]
        return f

    @staticmethod
    def skeleton(conversation: Mapping[str, Any]) -> Any:
        """The tools of each turn; whether the latest order was found; every error; the new order's status."""

        out: list[Any] = []
        for turn in conversation.get("turns") or []:
            marks = []
            for call in turn:
                result = call.get("result")
                if isinstance(result, dict) and result.get("error"):
                    marks.append(f"{call['name']}:error")
                if call["name"] == "get_latest_order" and isinstance(result, dict) and result.get("order", 1) is None:
                    marks.append("no order")
                if call["name"] == "place_new_order" and isinstance(result, dict):
                    marks.append(f"status={result.get('status')}")
            out.append([_turn_names(turn), sorted(set(marks))])
        return out

    @staticmethod
    def count(facts: Mapping[str, Any], cls: str) -> int | None:
        placed = facts.get("placed")
        if cls.endswith("reply") and isinstance(placed, dict) and isinstance(placed.get("order_lines"), list):
            return len(placed["order_lines"])
        items = facts.get("items")
        return len(items) if isinstance(items, list) else None

    @classmethod
    def eligible(cls, sample: Mapping[str, Any], scripted: Mapping[str, Any] | None) -> bool:
        return True

    # -- calls --

    @staticmethod
    def _health(row: Mapping[str, Any]) -> tuple[int, int]:
        """A stock row's level (high at 50, medium at 20, else low), then the lower warehouse, as the mock ranks them."""

        quantity = _int(row.get("stock_quantity"))
        high = row.get("high") if quantity is None else quantity >= 50
        medium = row.get("medium") if quantity is None else quantity >= 20
        return 3 if high else 2 if medium else 1, -int(row["warehouse_id"])

    @classmethod
    def _warehouse(cls, value: Any, old: Mapping[str, Any], new: Mapping[str, Any]) -> Any:
        number = _int(value)
        if number is None:
            return value
        if number == old.get("home") and new.get("home") is not None:
            return new["home"]
        others_old, others_new = old.get("others") or [], new.get("others") or []
        if number in others_old and len(others_new) == len(others_old):
            return others_new[others_old.index(number)]
        if cls.warehouses > 1 and old.get("home") and new.get("home"):
            return (new["home"] + number - old["home"] - 1) % cls.warehouses + 1
        return value

    @classmethod
    def _quantity(cls, value: Any, p: int, q: int, old: Mapping[str, Any], new: Mapping[str, Any]) -> Any:
        before = _clamp((old.get("quantity") or {}).get(str(old["items"][p])))
        now = _clamp((new.get("quantity") or {}).get(str(new["items"][q])))
        return now if before is not None and now is not None and _int(value) == before else value

    @staticmethod
    def _repeat(entries: list[tuple[Any, int | None]], n_old: int, n_new: int,
                make: Callable[[Any, int | None, int | None], Any]) -> list[Any]:
        """
        entries (an entry and the place of its item among the sample's
        items, None for none) in order, made for the request now: an item
        past the request's items is left out, and with more items the last
        item's run of entries is repeated for each further item.
        """

        last = max((p for _, p in entries if p is not None), default=None)
        out: list[Any] = []
        i = 0
        while i < len(entries):
            p = entries[i][1]
            j = i
            while p is not None and j + 1 < len(entries) and entries[j + 1][1] == p:
                j += 1
            group = [e for e, _ in entries[i:j + 1]]
            if p is None:
                out += [make(e, None, None) for e in group]
            elif p < n_new:
                out += [make(e, p, p) for e in group]
                if p == last:
                    for q in range(n_old, n_new):
                        out += [make(e, p, q) for e in group]
            i = j + 1
        return out

    @classmethod
    def calls(cls, real: Sequence[Mapping[str, Any]], old: Mapping[str, Any],
              new: Mapping[str, Any]) -> list[dict[str, Any]]:
        old_items, new_items = list(old.get("items") or []), list(new.get("items") or [])
        place = {item: p for p, item in enumerate(old_items)}
        n_old, n_new = len(old_items), len(new_items)

        def item_call(call: Mapping[str, Any], p: int | None, q: int | None) -> dict[str, Any]:
            arguments = copy.deepcopy(call["arguments"])
            if q is not None and isinstance(arguments, dict):
                arguments["item_id"] = new_items[q]
                if isinstance(arguments.get("warehouse_ids"), list):
                    arguments["warehouse_ids"] = [cls._warehouse(w, old, new) for w in arguments["warehouse_ids"]]
                return {"name": call["name"], "arguments": arguments}
            return other_call(call)

        def line(entry: Mapping[str, Any], p: int | None, q: int | None) -> dict[str, Any]:
            entry = dict(entry)
            if p is None or q is None:
                return entry
            entry["item_id"] = new_items[q]
            if "supply_warehouse_id" in entry:
                supplier = (new.get("supplier") or {}).get(str(new_items[q]))  # with more than one warehouse
                entry["supply_warehouse_id"] = supplier or cls._warehouse(entry["supply_warehouse_id"], old, new)
            if "quantity" in entry:
                entry["quantity"] = cls._quantity(entry["quantity"], p, q, old, new)
            return entry

        def other_call(call: Mapping[str, Any]) -> dict[str, Any]:
            arguments = copy.deepcopy(call["arguments"])
            if isinstance(arguments, dict):
                if "order_id" in arguments and _same(arguments["order_id"], old.get("latest")) and "latest" in new:
                    arguments["order_id"] = copy.deepcopy(new["latest"])
                if call["name"] == "place_new_order" and isinstance(arguments.get("items"), list):
                    entries = [(e, place.get(_int(e.get("item_id"))) if isinstance(e, dict) else None)
                               for e in arguments["items"]]
                    arguments["items"] = cls._repeat(entries, n_old, n_new, line)
            return {"name": call["name"], "arguments": arguments}

        entries = []
        for call in real:
            arguments = call.get("arguments")
            p = (place.get(_int(arguments.get("item_id")))
                 if call["name"] in ITEM_TOOLS and isinstance(arguments, dict) else None)
            entries.append((call, p))
        return cls._repeat(entries, n_old, n_new, item_call)

    # -- text --

    # What a reply may say of a new order's line.
    LINE_KEYS = ("item_id", "item_name", "item_price", "amount", "quantity", "stock_quantity_after", "supply_warehouse_id")
    LABELS = {
        "customer_id": "customer", "district_id": "district", "warehouse_id": "warehouse", "item_id": "item",
        "order_line_count": r"line count|order lines|lines|items", "quantity": r"quantity|qty",
        "stock_quantity_after": r"stock|remaining", "supply_warehouse_id": "warehouse", "line_number": r"line",
    }

    @classmethod
    def _scalar_pairs(cls, old: Mapping[str, Any], new: Mapping[str, Any],
                      keys: Iterable[str]) -> tuple[list[tuple[str, str]], list[tuple[str, str, str]]]:
        pairs: list[tuple[str, str]] = []
        labeled: list[tuple[str, str, str]] = []
        for key in keys:
            o, n = old.get(key), new.get(key)
            if isinstance(o, dict) or isinstance(n, dict):
                pairs += list(zip(_refs(o), _refs(n)))
                continue
            if o is None or n is None or isinstance(o, (list, bool)) or isinstance(n, (list, bool)):
                continue
            if len(_number_text(o)) >= 3 or (isinstance(o, str) and not _number_text(o).isdigit()):
                pairs += _pairs_of(o, n)
            elif key in cls.LABELS:
                labeled.append((cls.LABELS[key], _number_text(o), _number_text(n)))
        return pairs, labeled

    @staticmethod
    def _mentions(text: str, lines: Sequence[Mapping[str, Any]]) -> list[int]:
        """
        The new order's lines a piece of text names, by their index: by the
        item's name, or by its ID after the word item (a customer's ID can be
        an item's too).
        """

        return [i for i, line in enumerate(lines)
                if re.search(r"(?i)\bitem[^\d\n]{0,16}" + re.escape(str(line.get("item_id"))) + _END, text)
                or (line.get("item_name") and str(line["item_name"]) in text)]

    @classmethod
    def _blocks(cls, text: str, lines: Sequence[Mapping[str, Any]]) -> list[tuple[int, int, int]] | None:
        """The reply's numbered blocks of the new order's lines, one line each: (start, end, line index), or None."""

        starts = [m.start() for m in re.finditer(r"(?m)^[ \t]*\d+\.[ \t]", text)]
        if not starts:
            return None
        blocks: list[tuple[int, int, int | None]] = []
        for k, start in enumerate(starts):
            end = starts[k + 1] if k + 1 < len(starts) else None
            if end is None:  # the last: its line and what is indented under it
                end = text.find("\n", start)
                end = len(text) if end < 0 else end + 1
                while True:
                    m = re.match(r"(?:[ \t]*\n)*[ \t]+\S[^\n]*(?:\n|$)", text[end:])
                    if not m:
                        break
                    end += m.end()
            named = cls._mentions(text[start:end], lines)
            blocks.append((start, end, named[0] if len(named) == 1 else None))
        found = [b for b in blocks if b[2] is not None]
        if not found:
            return None
        # Only the run of blocks about the order's lines, numbered one after the other.
        run = blocks[blocks.index(found[0]):blocks.index(found[-1]) + 1]
        return [(a, b, i) for a, b, i in run if i is not None] if all(b[2] is not None for b in run) else None

    @classmethod
    def text(cls, real: str, old: Mapping[str, Any], new: Mapping[str, Any]) -> str:
        user_pairs, user_labeled = cls._scalar_pairs(old, new, ("customer_id", "district_id", "warehouse_id"))
        latest_pairs, _ = cls._scalar_pairs({"o": old.get("latest")}, {"o": new.get("latest")}, ("o",))
        old_placed = old.get("placed") if isinstance(old.get("placed"), dict) else {}
        new_placed = new.get("placed") if isinstance(new.get("placed"), dict) else {}
        top = [k for k in old_placed if k in new_placed and k != "order_lines"]
        placed_pairs, placed_labeled = cls._scalar_pairs(old_placed, new_placed, top)
        pairs = placed_pairs + latest_pairs + user_pairs
        labeled = placed_labeled + user_labeled
        old_lines = old_placed.get("order_lines") if isinstance(old_placed.get("order_lines"), list) else []
        new_lines = new_placed.get("order_lines") if isinstance(new_placed.get("order_lines"), list) else []
        n_old, n_new = len(old_lines), len(new_lines)
        line_keys = cls.LINE_KEYS

        def unit(body: str, i: int | None, j: int | None) -> str:
            """A piece about the order's line i, made about the request's line j."""

            if i is None or j is None:
                return substitute(body, pairs, labeled)
            more, more_labeled = cls._scalar_pairs(old_lines[i], new_lines[j], line_keys)
            return substitute(body, more + pairs, more_labeled + labeled)

        def plain(segment: str) -> str:
            """Text outside the numbered blocks, line by line: a run of lines that each name one line of the order
            (a list of stock levels, a table's rows) as the blocks are made; any other line with the order's values."""

            if not (old_lines and new_lines):
                return substitute(segment, pairs, labeled)
            out: list[str] = []
            run: list[tuple[str, int | None]] = []
            for piece in segment.split("\n"):
                named = cls._mentions(piece, old_lines)
                if len(named) == 1:
                    run.append((piece, named[0]))
                    continue
                out += cls._repeat(run, n_old, n_new, unit)
                run = []
                out.append(unit(piece, None, None))
            out += cls._repeat(run, n_old, n_new, unit)
            return "\n".join(out)

        blocks = cls._blocks(real, old_lines) if old_lines and new_lines else None
        if blocks is None:
            return plain(real)
        head, tail = real[:blocks[0][0]], real[blocks[-1][1]:]
        entries = [(real[start:end], index) for start, end, index in blocks]
        # A line's block, or the last line's again for each further line; numbered again, as far apart as before.
        made = cls._repeat(entries, n_old, n_new, unit)

        def trailing(body: str) -> str:
            return re.search(r"\s*$", body).group(0)  # type: ignore[union-attr]

        separator = trailing(entries[0][0]) if len(entries) > 1 else "\n"
        bodies = [re.sub(r"^([ \t]*)\d+\.", lambda m, k=k: f"{m.group(1)}{k + 1}.", body.rstrip(), count=1)
                  for k, body in enumerate(made)]
        middle = separator.join(bodies) + (trailing(entries[-1][0]) if bodies else "")
        return plain(head) + middle + plain(tail)

    @classmethod
    def answer(cls, sample: Mapping[str, Any], facts: Mapping[str, Any],
               scripted: Mapping[str, Any] | None) -> dict[str, Any]:
        real = sample["answer"]
        if real.get("calls"):
            return {"calls": cls.calls(real["calls"], sample["facts"], facts), "text": None}
        return {"calls": [], "text": cls.text(real.get("text") or "", sample["facts"], facts)}


RULES: dict[str, Any] = {"task8": Task8, "tpcc": TPCC}


# ============================================================
# A replay file and its draws
# ============================================================

@dataclasses.dataclass
class Picked:
    """A drawn sample, its latency and the answer with the request's values put in."""

    seconds: float
    n: int
    index: int
    answer: dict[str, Any]
    tokens: dict[str, int]
    eligible: int
    source: dict[str, Any]

    def note(self) -> dict[str, Any]:
        return {"sample": self.index, "eligible": self.eligible, **self.source}


class Replay:
    """
    A replay file (load): pick() draws a call's sample and makes its
    answer; draw() a latency from the whole class (for a call no sample
    fits); calibration is the file as sampled_model's Calibration (cost,
    describe). Thread-safe.
    """

    def __init__(self, data: Mapping[str, Any], path: str, sha256: str, seed: int | str) -> None:
        if data.get("format") != FORMAT:
            raise ValueError(f"{path}: not a replay file of format {FORMAT}")
        self.rules = RULES[data["rules"]]
        self.samples: dict[str, list[dict[str, Any]]] = {c: e["samples"] for c, e in data["classes"].items()}
        self.seed = seed
        self._counts: Counter[tuple[str, str]] = Counter()
        self._lock = threading.Lock()
        classes = {}
        for name, samples in self.samples.items():
            if not samples:
                raise ValueError(f"{path}: class {name!r} has no samples")

            def mean(key: str, samples: list[dict[str, Any]] = samples) -> float:
                return round(statistics.fmean(float(s["tokens"].get(key) or 0) for s in samples), 3)

            classes[name] = sm.ClassCalibration(
                seconds=tuple(float(s["seconds"]) for s in samples),
                prompt_tokens=mean("prompt_tokens"), cached_tokens=mean("cached_tokens"),
                completion_tokens=mean("completion_tokens"), calls=len(samples),
                agreed=sum(1 for s in samples if s.get("agreed")), exact=sum(1 for s in samples if s.get("exact")),
            )
        self.calibration = sm.Calibration(
            workload=data["workload"], model=data["model"], served_models=tuple(data.get("served_models", ())),
            dates=tuple(data.get("dates", ())), price=dict(data["price_per_million"]), classes=classes,
            sha256=sha256, path=path,
        )

    def describe(self) -> dict[str, Any]:
        return {**sm.describe(self.calibration), "replay": FORMAT, "rules": self.rules.name}

    def _n(self, request: str, cls: str) -> int:
        with self._lock:
            n = self._counts[(request, cls)]
            self._counts[(request, cls)] += 1
        return n

    def _rng(self, request: str, cls: str, n: int) -> random.Random:
        # The draw of sampled_model.Sampler: a str seed is hashed with SHA-512, the same in every process.
        return random.Random(f"{self.seed}/{request}/{cls}/{n}")

    def draw(self, request: str, cls: str) -> tuple[float, int]:
        """A latency of the class, as Sampler.draw: for a call no sample fits."""

        samples = self._class(cls)
        n = self._n(request, cls)
        rng = self._rng(request, cls, n)
        return float(samples[rng.randrange(len(samples))]["seconds"]), n

    def _class(self, cls: str) -> list[dict[str, Any]]:
        samples = self.samples.get(cls)
        if samples is None:
            raise ValueError(f"the replay file {self.calibration.path} has no class {cls!r}")
        return samples

    def candidates(self, cls: str, conversation: Mapping[str, Any],
                   scripted: Mapping[str, Any] | None) -> tuple[list[int], dict[str, Any]]:
        """The indexes of the samples a call may draw, and the request's facts."""

        samples = self._class(cls)
        facts = self.rules.facts(conversation)
        skeleton = _canon(self.rules.skeleton(conversation))
        fit = [i for i, s in enumerate(samples)
               if s["skeleton_key"] == skeleton and self.rules.eligible(s, scripted)]
        count = self.rules.count(facts, cls)
        if fit and count is not None:
            counts = {i: samples[i].get("count") for i in fit}
            have = sorted({c for c in counts.values() if c is not None})
            if have:
                # The same number of items, else the nearest: more (lines left out) before fewer (repeated).
                best = min(have, key=lambda c: (abs(c - count), c < count))
                fit = [i for i in fit if counts[i] == best]
        return fit, facts

    def pick(self, request: str, cls: str, conversation: Mapping[str, Any],
             scripted: Mapping[str, Any] | None = None) -> Picked | None:
        """The call's sample and its answer for the request now; None (and no draw) when no sample fits."""

        fit, facts = self.candidates(cls, conversation, scripted)
        if not fit:
            return None
        n = self._n(request, cls)
        index = fit[self._rng(request, cls, n).randrange(len(fit))]
        sample = self.samples[cls][index]
        made = self.rules.answer(sample, facts, scripted)
        return Picked(seconds=float(sample["seconds"]), n=n, index=index, answer=made, tokens=dict(sample["tokens"]),
                      eligible=len(fit), source=dict(sample["source"]))


def is_replay(path: str | Path) -> bool:
    """Whether a file is a replay file (not a sampled_model calibration)."""

    try:
        with open(path, encoding="utf-8") as f:
            head = f.read(4096)
    except OSError:
        return False
    return f'"format": "{FORMAT}"' in head


def load(path: str | Path, seed: int | str) -> Replay:
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    for samples in (e["samples"] for e in data["classes"].values()):
        for s in samples:
            s["skeleton_key"] = _canon(s["skeleton"])
            s["shape_key"] = _canon(answer_shape(s.get("scripted") or s["answer"]))
    return Replay(data, str(path), hashlib.sha256(raw).hexdigest(), seed)


def response(answer: Mapping[str, Any], tokens: Mapping[str, int]) -> Any:
    """A ModelResponse of an answer, made as the SDK's chat completions model makes one from a server's reply."""

    from agents.items import ModelResponse
    from agents.models.chatcmpl_converter import Converter
    from agents.usage import Usage
    from openai.types.chat import ChatCompletion

    calls = answer.get("calls") or []
    message: dict[str, Any] = {"role": "assistant", "content": None if calls else (answer.get("text") or "")}
    if calls:
        message["tool_calls"] = [
            {"id": f"call_{uuid.uuid4().hex[:24]}", "type": "function",
             "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
            for c in calls
        ]
    prompt, completion = int(tokens.get("prompt_tokens") or 0), int(tokens.get("completion_tokens") or 0)
    completion_reply = ChatCompletion.model_validate({
        "id": f"chatcmpl-{uuid.uuid4().hex}", "object": "chat.completion", "created": 0, "model": "replay",
        "choices": [{"index": 0, "finish_reason": "tool_calls" if calls else "stop", "message": message}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion,
                  "prompt_tokens_details": {"cached_tokens": int(tokens.get("cached_tokens") or 0)}},
    })
    usage = completion_reply.usage
    assert usage is not None
    return ModelResponse(
        output=Converter.message_to_output_items(completion_reply.choices[0].message),
        usage=Usage(requests=1, input_tokens=prompt, output_tokens=completion, total_tokens=prompt + completion,
                    input_tokens_details=usage.prompt_tokens_details,  # type: ignore[arg-type]
                    output_tokens_details=usage.completion_tokens_details),  # type: ignore[arg-type]
        response_id=None,
    )


# ============================================================
# Building a replay file
# ============================================================

def _sibling(calls: Path, suffix: str) -> Path:
    return calls.with_name(calls.name.removesuffix(".calls.jsonl") + suffix)


def _requests_ok(calls_path: Path) -> set[tuple[Any, ...]] | None:
    """The requests that ended well: (method, request) of task8's requests.jsonl or a TPC-C records.jsonl."""

    for suffix, key, good in ((".requests.jsonl", "request_id", ("booked",)), (".records.jsonl", "label", ("SUCCESS",))):
        path = _sibling(calls_path, suffix)
        if path.exists():
            ok = set()
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    if (r.get("outcome") or r.get("status")) in good:
                        ok.add((r.get("method"), r.get(key)))
            return ok
    return None


def build(rules_name: str, paths: Sequence[Path], workload: str, model: str, class_field: str,
          dates: Iterable[str], price: Mapping[str, float] | None = None) -> dict[str, Any]:
    rules = RULES[rules_name]
    by_class: dict[str, list[dict[str, Any]]] = {}
    served: set[str] = set()
    left_out: Counter[str] = Counter()
    sources = []
    for path in paths:
        exchanges: dict[int, dict[str, Any]] = {}
        with gzip.open(_sibling(path, ".exchanges.jsonl.gz"), "rt", encoding="utf-8") as f:
            for line in f:
                e = json.loads(line)
                exchanges[int(e["seq"])] = e
        ok = _requests_ok(path)
        if ok is None:
            raise ValueError(f"{path}: no requests.jsonl or records.jsonl beside it")
        raw = path.read_bytes()
        sources.append({"file": path.name, "sha256": hashlib.sha256(raw).hexdigest()})
        for k, line in enumerate(raw.decode("utf-8").splitlines()):
            if not line.strip():
                continue
            call = json.loads(line)
            cls = str(call[class_field])
            request = call.get("request_id") or call.get("label")
            if call.get("error") or call.get("retries") or (call.get("method"), request) not in ok:
                left_out[cls] += 1
                continue
            if call.get("served_model"):
                served.add(str(call["served_model"]))
            exchange = exchanges[int(call["exchanges"][-1])]
            conversation = conversation_of_messages(exchange["request_body"]["messages"])
            facts = rules.facts(conversation)
            answer = call["answer"]
            sample = {
                "seconds": round(float(call["model_seconds"]), 6),
                "tokens": {k: int(call.get(k) or 0) for k in ("prompt_tokens", "cached_tokens", "completion_tokens")},
                "answer": answer,
                # What the scripted model answers to the same conversation, where it differs (the rules that use it).
                "scripted": call.get("scripted") if rules.needs_scripted and not call.get("exact") else None,
                "agreed": bool(call.get("agreed")),
                "exact": bool(call.get("exact")),
                "skeleton": rules.skeleton(conversation),
                "count": rules.count(facts, cls),
                "facts": facts,
                "source": {"file": path.name, "line": k + 1, "request": request},
            }
            by_class.setdefault(cls, []).append(sample)
    classes = {}
    for cls, samples in by_class.items():
        seconds = [s["seconds"] for s in samples]
        classes[cls] = {
            "calls": len(samples),
            "left_out": left_out.get(cls, 0),
            "mean_seconds": round(statistics.fmean(seconds), 6),
            "p95_seconds": round(sorted(seconds)[max(0, math.ceil(0.95 * len(seconds)) - 1)], 6),
            "samples": samples,
        }
    return {
        "format": FORMAT,
        "rules": rules_name,
        "workload": workload,
        "model": model,
        "served_models": sorted(served),
        "dates": sorted(set(dates)),
        "price_per_million": dict(price or sm.GPT_4O_PRICE),
        "class_field": class_field,
        "sources": sources,
        "classes": classes,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build", help="a replay file from recorded calls and their exchanges")
    make.add_argument("rules", choices=sorted(RULES))
    make.add_argument("calls", nargs="+", type=Path)
    make.add_argument("--workload", help="default: task8-openai-agents-c2 or agent-tpcc-w1")
    make.add_argument("--model", default="gpt-4o")
    make.add_argument("--class-field", help="default: stage (task8) or class (tpcc)")
    make.add_argument("--date", action="append", help="a date of the calls, YYYY-MM-DD (repeatable; default: the exchanges')")
    make.add_argument("--out", type=Path, required=True)
    show = sub.add_parser("show", help="a replay file's classes")
    show.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    if args.command == "build":
        dates = args.date
        if not dates:
            dates = set()
            for path in args.calls:
                with gzip.open(_sibling(path, ".exchanges.jsonl.gz"), "rt", encoding="utf-8") as f:
                    for line in f:
                        started = json.loads(line).get("started_at")
                        if started:
                            dates.add(dt.datetime.fromtimestamp(started, dt.timezone.utc).date().isoformat())
        data = build(
            args.rules, args.calls,
            args.workload or {"task8": "task8-openai-agents-c2", "tpcc": "agent-tpcc-w1"}[args.rules],
            args.model, args.class_field or {"task8": "stage", "tpcc": "class"}[args.rules], dates,
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        load(args.out, 0)  # it reads back
        print(f"{args.out}: {sum(c['calls'] for c in data['classes'].values())} samples in {len(data['classes'])} classes")
        args.path = args.out
    replay = load(args.path, 0)
    raw = json.loads(args.path.read_text(encoding="utf-8"))["classes"]
    c = replay.calibration
    print(f"{c.workload}, {c.model} {list(c.served_models)}, {list(c.dates)}, rules {replay.rules.name}")
    print(f"{'class':24} {'calls':>5} {'left':>4} {'mean s':>7} {'p95 s':>7} {'prompt':>7} {'out':>5} {'forms':>5}")
    for name, k in c.classes.items():
        forms = len({_canon(s["skeleton"]) for s in replay.samples[name]})
        print(f"{name:24} {k.calls:5d} {raw[name]['left_out']:4d} {statistics.fmean(k.seconds):7.3f} "
              f"{raw[name]['p95_seconds']:7.3f} {k.prompt_tokens:7.0f} {k.completion_tokens:5.0f} {forms:5d}")


if __name__ == "__main__":
    main()
