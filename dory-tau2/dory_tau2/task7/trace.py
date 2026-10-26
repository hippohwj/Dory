"""What Dory did for each workflow, from its DEBUG events and their times.

Dory logs one event per thing an attempt does ("Dory <workflow ID> a1
VALIDATE begin V", "... REPAIR claim 3:agent_response", "... committed
SUCCESS in attempt 1"). For the three Dory methods every metric below comes
from these events, so they are measured the same way whatever the host:

    attempts             validation transactions (V), as the reference counts
    db_conflicts         V ended by a serialization failure or deadlock
    deviation_rollbacks  V rolled back because a step's result changed: Dory's
                         counterpart of the reference's cache-miss rollback
    repairs              runs of the workflow function in repair
    reuses               compute steps that returned a recorded output instead
                         of calling the model: taken in V, claimed or reused in
                         repair (the reference's cache reuses)
    transactions         each V: its duration and how it ended
    preparation_seconds  the first run of the function, outside V
    repair_seconds       the runs in repair, outside V
    backoff_seconds      Dory's waits before validating again after a conflict
"""

from __future__ import annotations

import logging
import re
import threading
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

_ATTEMPT = re.compile(r"^a(\d+) (PREPARE|VALIDATE|REPAIR) (.*)$")
_CONFLICT = re.compile(r"^a\d+ VALIDATE (\w+): validate again in ([0-9.eE+-]+)s$")


class DoryEvents(logging.Handler):
    """Every Dory event logged in this process, by workflow ID, with its time."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self._lock = threading.Lock()
        self.events: dict[str, list[tuple[float, str]]] = defaultdict(list)

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if not message.startswith("Dory "):
            return
        workflow_id, _, text = message[5:].partition(" ")
        with self._lock:
            self.events[workflow_id].append((record.created, text))

    def of(self, workflow_id: str) -> list[tuple[float, str]]:
        with self._lock:
            return list(self.events.get(workflow_id, ()))


@contextmanager
def capturing() -> Iterator[DoryEvents]:
    """Capture Dory's events while the block runs (the dory logger at DEBUG)."""
    handler = DoryEvents()
    log = logging.getLogger("dory")
    level = log.level
    log.setLevel(logging.DEBUG)
    log.addHandler(handler)
    try:
        yield handler
    finally:
        log.removeHandler(handler)
        log.setLevel(level)


def _step_name(key: str) -> str:
    """The step's name from its key, "3:agent_response" (a host may qualify it)."""
    return key.split(":", 1)[-1].rstrip(":").rsplit(".", 1)[-1]


def dory_metrics(
    events: list[tuple[float, str]], is_compute: Callable[[str], bool]
) -> dict[str, Any]:
    """The metrics of one Dory workflow from its events. is_compute tells a
    compute step's name from a db step's."""
    m: dict[str, Any] = {
        "attempts": 0, "db_conflicts": 0, "deviation_rollbacks": 0, "other_aborts": 0,
        "repairs": 0, "reuses": 0, "transactions": [], "preparation_seconds": 0.0,
        "repair_seconds": 0.0, "backoff_seconds": 0.0, "dory_attempts": 0,
    }
    v_start: Any = None
    run_start: Any = None
    run_phase = ""

    def end_v(t: float, outcome: str) -> None:
        nonlocal v_start
        if v_start is not None:
            m["transactions"].append({"seconds": t - v_start, "outcome": outcome})
            v_start = None

    for t, text in events:
        conflict = _CONFLICT.match(text)
        if conflict:
            end_v(t, "conflict")
            m["db_conflicts"] += 1
            m["backoff_seconds"] += float(conflict.group(2))
            continue
        if text.startswith("committed "):
            end_v(t, "commit")
            continue
        if text.startswith("fails:"):
            if v_start is not None:
                end_v(t, "error")
                m["other_aborts"] += 1
            continue
        match = _ATTEMPT.match(text)
        if match is None:
            continue
        number, phase, action = match.groups()
        m["dory_attempts"] = max(m["dory_attempts"], int(number))
        if action.startswith("run the function"):
            run_start, run_phase = t, phase
            if phase == "REPAIR":
                m["repairs"] += 1
        elif action.startswith(("memo complete", "memo incomplete")) and run_start is not None:
            key = "preparation_seconds" if run_phase == "PREPARE" else "repair_seconds"
            m[key] += t - run_start
            run_start = None
        elif phase == "VALIDATE" and action == "begin V":
            v_start = t
            m["attempts"] += 1
        elif phase == "VALIDATE" and action.endswith("roll back V"):
            end_v(t, "deviation")
            m["deviation_rollbacks"] += 1
        elif phase == "VALIDATE" and action.startswith("take recorded output "):
            m["reuses"] += is_compute(_step_name(action.split()[3]))
        elif phase == "REPAIR" and action.startswith(("claim ", "reuse ")):
            m["reuses"] += is_compute(_step_name(action.split()[1]))
    return m
