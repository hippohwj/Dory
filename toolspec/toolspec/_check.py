"""check_observation: did the agent see what the committing transaction read?

A reduced observation proves less than the raw value: it says that the
decision's premise held, not that the value did not move. A consistency
check of a run compares each observation with the projection of the raw
value as the committing transaction read it, which the application
records in that transaction (task 8: the booking's seats_before in
booking_audit). The value at commit is the wrong reference: a booking
that takes the last two seats leaves none, and a search that said "seats
for 2" was right.
"""

from __future__ import annotations

from typing import Any, Callable, Union

from ._spec import ToolSpec


def check_observation(
    projection: Union[ToolSpec, Callable[[Any], Any]], raw: Any, observed: Any
) -> bool:
    """Whether observed is the projection of raw: a derived tool's own
    projection (a raw tool's observation is the value itself), or the
    function given."""

    if isinstance(projection, ToolSpec):
        if projection.project is None:
            return raw == observed
        return projection.project(raw) == observed
    return projection(raw) == observed
