"""ToolSpec, a tool as data, and derive, a tool that returns less.

A ToolSpec is what the agent frameworks call a tool: a name, a
description, the JSON Schema of its input and of its output, whether it
only reads, and its function, fn(session, **args), which runs its SQL on
the session it is given. The fields follow the shape of MCP's and the
OpenAI Agents SDK's tool definitions; only the shape is borrowed, and the
tool runs in the caller's process on the caller's session.

derive makes a new ToolSpec from a raw one and a projection, a pure
function of the raw result: the new tool runs the raw tool and then the
projection, in the same call, so whoever records or validates the call
sees only the projected result. It keeps the raw tool's name, so the
agent calls it as before. Reducing in the tool rather than in the prompt
is the point: a step whose raw result changed but whose returned result
did not is no deviation for a runtime that validates what steps returned
(Dory), while a prompt trimmed afterwards still leaves the raw result to
be validated.

A procedure tool is a ToolSpec whose function calls other tools on the
session it was given; it is one step for whoever runs it. Its rules
(the README has them too):

1. every inner call uses the session the procedure was given;
2. it opens no transaction, never commits, and calls tools, never the
   host's steps;
3. each execution starts with fresh local values and computes them again,
   so a replay of it reads current data;
4. only its return value reaches the agent and the runtime.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import Any, Callable, Optional

from . import _hooks


@dataclasses.dataclass(frozen=True)
class ToolSpec:
    """A tool. Call it as spec(session, **args): it runs fn, applies the
    projection if it has one, tells the hooks and returns the result."""

    name: str
    description: str
    input_schema: Mapping[str, Any]
    fn: Callable[..., Any]
    output_schema: Optional[Mapping[str, Any]] = None
    read_only: bool = False
    # What the caller gets instead of fn's result (derive); None: fn's result.
    project: Optional[Callable[[Any], Any]] = None
    # The tool this one was derived from.
    raw: Optional[ToolSpec] = None

    def __call__(self, session: Any, **args: Any) -> Any:
        result = self.fn(session, **args)
        returned = result if self.project is None else self.project(result)
        _hooks.notify(self.name, args, result, returned)
        return returned

    @property
    def reduced(self) -> bool:
        """Whether the tool returns a projection of its raw result."""
        return self.project is not None


def derive(
    raw: ToolSpec,
    project: Optional[Callable[[Any], Any]] = None,
    *,
    each_item: Optional[Callable[[Any], Any]] = None,
    output_schema: Mapping[str, Any],
    description: Optional[str] = None,
) -> ToolSpec:
    """A tool that runs raw and returns project(its result), or, for a tool
    that returns a list, each_item applied to every item; one of the two.
    It keeps raw's name and input; its output schema is the one given, and
    its description raw's unless one is given. Deriving from a derived tool
    applies both projections, raw's first."""

    if (project is None) == (each_item is None):
        raise ValueError("derive takes a projection or each_item, not both and not neither")
    if project is None:
        assert each_item is not None
        item = each_item

        def project(value: Any) -> Any:
            return [item(v) for v in value]

    if raw.project is not None:
        first, then = raw.project, project

        def project(value: Any) -> Any:  # noqa: F811
            return then(first(value))

    return dataclasses.replace(
        raw,
        description=raw.description if description is None else description,
        output_schema=output_schema,
        project=project,
        raw=raw,
    )
