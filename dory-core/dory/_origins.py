"""Where the values of a run came from (design §3.1): the lineage of the
steps, kept beside the workflow function's values instead of in them.

A step call returns its result as a plain value, as the host would without
Dory. For the run of the workflow function, the attempt records which step
call produced each result object and each value inside it, by the object's
identity. A later step call looks up the objects in its arguments, through
tuples, lists, dicts and sets: the steps found are its parents. So the
lineage forms from how the workflow function passes results along, and the
function's code is the same with Dory as without:

    order = read_order(order_id)                  # parents none
    proposal = propose_refund(model, order)       # parents: read_order
    create_refund(wid, proposal["amount_cents"])  # parents: propose_refund

The fields of other objects are recorded with a result (reply.content of a
model's reply), but not followed when arguments are looked up: an object the
workflow code built shares constants with recorded ones, which would make
steps its parents that it does not read. Computing on results makes new
objects, which carry no lineage, as an RDD's data does not once collected.
Dory's operations (_ops.py: @dory.op, dory.min, ...) compute the same values
and record them as coming from the steps of their inputs, as an RDD's
transformations do.

Python shares some objects across the process: None, True and False, small
integers and one-character strings. Their identity cannot tell where they
came from, so a step's or an operation's result that would be a shared
integer or string is handed out as an object of its own, of a subclass
(TrackedInt, TrackedStr) equal to it and usable wherever it is. None and
booleans carry no lineage. A step function gets its arguments as plain
values of their own types.
"""

from __future__ import annotations

import copy
import dataclasses
import types
from collections.abc import Collection, ItemsView, Iterator, KeysView, ValuesView
from typing import Any

from ._types import StepKey

# How deep the fields of a result's objects are recorded; containers do not count.
_DEPTH = 8


class TrackedInt(int):
    """An int a step or an operation produced, with an identity of its own."""

    __slots__ = ()


class TrackedStr(str):
    """A str a step or an operation produced, with an identity of its own."""

    __slots__ = ()


_TRACKED: dict[type, type] = {int: TrackedInt, TrackedInt: TrackedInt, str: TrackedStr, TrackedStr: TrackedStr}
_PLAIN: dict[type, type] = {TrackedInt: int, TrackedStr: str}


def _shared(v: Any) -> bool:
    """Whether v may be the same object as an equal value from elsewhere."""
    t = type(v)
    return (
        v is None
        or t is bool
        or (t is int and -5 <= v <= 256)
        or (t is str and len(v) <= 1)
        or (t is tuple and not v)
    )


class Origins:
    """The steps the values of one run of the workflow function came from."""

    def __init__(self) -> None:
        # id(object) -> (the object, kept alive so its id is not reused; its steps)
        self._table: dict[int, tuple[Any, frozenset[StepKey]]] = {}

    def record(self, value: Any, step: StepKey) -> Any:
        """A step's decoded result, a new value of this run: record it and
        everything in it as coming from step."""
        return self._own(value, frozenset({step}), copy_scalars=False, seen={})

    def derive(self, value: Any, sources: Collection[StepKey]) -> Any:
        """An operation's result: record it as coming from sources. Its
        scalars and builtin containers are new objects, and a recorded object
        it returns as it is comes back as a copy, so that the values it
        shares with its inputs keep their own steps."""
        if not sources:
            return value
        if _container(value) is None and type(value) not in _TRACKED and type(value) is not float:
            if self._known(value):
                try:
                    value = copy.copy(value)
                except Exception:  # noqa: BLE001 - an object that cannot be copied keeps its steps
                    return value
        return self._own(value, frozenset(sources), copy_scalars=True, seen={})

    def sources_of(self, value: Any) -> set[StepKey]:
        """The steps the objects in value came from, as far as recorded:
        value and what tuples, lists, dicts and sets in it hold."""
        found: set[StepKey] = set()
        for obj in _walk(value, fields=False):
            entry = self._table.get(id(obj))
            if entry is not None and entry[0] is obj:
                found |= entry[1]
        return found

    def _own(
        self, v: Any, sources: frozenset[StepKey], *, copy_scalars: bool, seen: dict[int, Any]
    ) -> Any:
        t = type(v)
        if v is None or t is bool:
            return v
        if t in _TRACKED:
            if copy_scalars or _shared(v):
                v = _TRACKED[t](v)
            self._add(v, sources)
            return v
        if t is float:
            if copy_scalars:
                v = v * 1.0  # a new float: an operation may return one of its inputs
            self._add(v, sources)
            return v
        if t in (dict, list, tuple):
            if id(v) in seen:  # a container that holds itself
                return seen[id(v)]
            if t is tuple and not v:
                return v
            if t is dict:
                new: Any = {}
                seen[id(v)] = new
                for k, x in v.items():
                    new[k] = self._own(x, sources, copy_scalars=copy_scalars, seen=seen)
            elif t is list:
                new = []
                seen[id(v)] = new
                new.extend(self._own(x, sources, copy_scalars=copy_scalars, seen=seen) for x in v)
            else:
                new = tuple(self._own(x, sources, copy_scalars=copy_scalars, seen=seen) for x in v)
                seen[id(v)] = new
            self._add(new, sources)
            return new
        # Any other object is recorded as it is, with the objects in its fields.
        for obj in _walk(v, fields=True):
            self._add(obj, sources)
        return v

    def _known(self, obj: Any) -> bool:
        entry = self._table.get(id(obj))
        return entry is not None and entry[0] is obj

    def _add(self, obj: Any, sources: frozenset[StepKey]) -> None:
        """Record obj as coming from sources, unless it is shared or already
        recorded: a value recorded once keeps the steps it came from."""
        if not _shared(obj) and not self._known(obj):
            self._table[id(obj)] = (obj, sources)


def _container(v: Any) -> Any:
    """The items of v if it is a tuple, list, dict, set or dict view to
    look into; None otherwise."""
    if isinstance(v, (list, tuple, set, frozenset, KeysView, ItemsView)):
        return v
    if isinstance(v, dict):
        return v.values()
    if isinstance(v, ValuesView):
        return v
    return None


def _walk(value: Any, *, fields: bool) -> Iterator[Any]:
    """value and the objects in it, each once: through tuples, lists, dicts,
    sets and dict views, and with fields also through the fields of other
    objects (dataclasses, pydantic models, objects with a __dict__)."""
    seen: set[int] = set()
    stack: list[tuple[Any, int]] = [(value, 0)]
    while stack:
        v, depth = stack.pop()
        if id(v) in seen or _shared(v):
            continue
        seen.add(id(v))
        yield v
        t = type(v)
        if t in _TRACKED or t is float or isinstance(v, (str, bytes, bytearray)):
            continue
        items = _container(v)
        if items is not None:
            stack.extend((x, depth) for x in items)
        elif (
            fields
            and depth < _DEPTH
            and not isinstance(v, (type, types.ModuleType))
            and not callable(v)
        ):
            if dataclasses.is_dataclass(v):
                values = [getattr(v, f.name, None) for f in dataclasses.fields(v)]
            else:
                values = list(getattr(v, "__dict__", {}).values())
            stack.extend((x, depth + 1) for x in values)


def plain(value: Any) -> Any:
    """value with the tracked ints and strs in it turned back into plain
    ones: through tuples, lists, dicts, sets and their subclasses, and the
    fields of dataclasses. Without them value comes back as it is; a
    container or dataclass that had them comes back as a copy."""
    t = type(value)
    if t in _PLAIN:
        return _PLAIN[t](value)
    if isinstance(value, tuple):
        items = [plain(x) for x in value]
        if all(a is b for a, b in zip(items, value)):
            return value
        return t(*items) if hasattr(value, "_fields") else t(items)
    if isinstance(value, list):
        items = [plain(x) for x in value]
        if all(a is b for a, b in zip(items, value)):
            return value
        if t is list:
            return items
        new = copy.copy(value)
        new[:] = items
        return new
    if isinstance(value, dict):
        pairs = [(plain(k), plain(x)) for k, x in value.items()]
        if all(a is k and b is x for (a, b), (k, x) in zip(pairs, value.items())):
            return value
        if t is dict:
            return dict(pairs)
        new = copy.copy(value)  # keeps a defaultdict's factory
        new.clear()
        new.update(dict(pairs))  # a mapping: a Counter takes its counts as they are
        return new
    if isinstance(value, (set, frozenset)):
        items = [plain(x) for x in value]
        if all(a is b for a, b in zip(items, value)):
            return value
        return t(items)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        changes = {}
        for f in dataclasses.fields(value):
            if hasattr(value, f.name):
                x = getattr(value, f.name)
                p = plain(x)
                if p is not x:
                    changes[f.name] = p
        if not changes:
            return value
        new = copy.copy(value)
        for name, x in changes.items():
            object.__setattr__(new, name, x)  # a frozen dataclass too
        return new
    return value
