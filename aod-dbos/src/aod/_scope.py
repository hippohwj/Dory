"""The round in progress, carried in a ContextVar.

Replaces the DBOSContext.aod field of the 1.5 design: AoD's decorators look
the round up here instead of DBOS dispatching to AoD.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from ._phases import PhaseContext, RoundState
    from ._scheduler import TaskScheduler


@dataclass(eq=False)
class RoundScope:
    """One round: what LifecycleController passes to its phase methods and
    what AoD's decorators find in the ContextVar."""

    owner: object  # the AoD instance whose workflow is running
    ctx: PhaseContext
    scheduler: TaskScheduler

    @property
    def state(self) -> RoundState:
        return self.ctx.state


_current: ContextVar[Optional[RoundScope]] = ContextVar("aod_round_scope", default=None)


def current_scope() -> Optional[RoundScope]:
    return _current.get()


@contextmanager
def enter_scope(scope: RoundScope) -> Iterator[RoundScope]:
    token = _current.set(scope)
    try:
        yield scope
    finally:
        _current.reset(token)
