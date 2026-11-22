"""Hooks: what each tool call returned, as digests.

Every call of a ToolSpec tells the listeners its tool's name, its
arguments, and a digest of the raw result and of the result the caller
got. For a raw tool the two are the same; for a derived one (derive) they
differ when the projection left something out. Across the executions of
one call, the digests show when the raw result changed and the returned
one did not: the changes a reduced observation kept from the agent and
from validation. They count no conflicts and no model calls; those come
from comparing runs with and without the reduction.

Listeners are process-wide and called in the calling thread. With none
registered, a call computes no digest.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import threading
from typing import Any, Callable


@dataclasses.dataclass(frozen=True)
class ToolCall:
    """One call of a tool: its name, its arguments and the two digests."""

    name: str
    args: dict[str, Any]
    raw_digest: str
    returned_digest: str

    @property
    def reduced(self) -> bool:
        """Whether the caller got something else than the raw result."""
        return self.raw_digest != self.returned_digest


_lock = threading.Lock()
_listeners: list[Callable[[ToolCall], None]] = []


def digest(value: Any) -> str:
    """A short digest of a JSON value: equal values, equal digests (the
    first 16 hex digits of the SHA-256 of its JSON with sorted keys)."""

    text = json.dumps(value, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def add_listener(listener: Callable[[ToolCall], None]) -> Callable[[], None]:
    """Call listener after every tool call; returns the function that removes it."""

    with _lock:
        _listeners.append(listener)

    def remove() -> None:
        with _lock:
            if listener in _listeners:
                _listeners.remove(listener)

    return remove


def notify(name: str, args: dict[str, Any], raw: Any, returned: Any) -> None:
    with _lock:
        listeners = list(_listeners)
    if not listeners:
        return
    raw_digest = digest(raw)
    call = ToolCall(name, dict(args), raw_digest, raw_digest if returned is raw else digest(returned))
    for listener in listeners:
        listener(call)
