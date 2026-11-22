"""Variant: a named set of tools, one per name, that a run uses.

A comparison runs the same agent and workload with different variants,
the raw tools and the reduced ones, under the same tool names, so the
agent code does not change with the variant. Within a run the variant
is fixed: its tools, projections and schemas stay as they are through
validation and repair.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from typing import Any, Callable

from ._spec import ToolSpec


@dataclasses.dataclass(frozen=True)
class Variant:
    name: str
    tools: tuple[ToolSpec, ...]

    def __post_init__(self) -> None:
        names = [t.name for t in self.tools]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise ValueError(f"variant {self.name}: more than one tool named {', '.join(twice)}")

    def __getitem__(self, name: str) -> ToolSpec:
        for tool in self.tools:
            if tool.name == name:
                return tool
        raise KeyError(f"variant {self.name} has no tool {name!r}")

    def __iter__(self) -> Iterator[ToolSpec]:
        return iter(self.tools)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(t.name for t in self.tools)

    def table(self, wrap: Callable[[ToolSpec], Any] = lambda spec: spec) -> dict[str, Any]:
        """Name -> wrap(tool), for a host's table of tools (a host adapter
        wraps each tool as that host calls tools)."""
        return {t.name: wrap(t) for t in self.tools}
