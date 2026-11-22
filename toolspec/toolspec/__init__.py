"""toolspec: tools as data, and observation reduction declared on them.

    ToolSpec           a tool: name, description, input and output JSON
                       Schema, read-only flag, fn(session, **args)
    derive             a tool that runs a raw one and returns a projection
                       of its result, under the raw tool's name
    Variant            the tools a run uses, such as raw or reduced
    add_listener       hooks: each call's raw and returned digests
    check_observation  an observation against the projection of the raw
                       value the committing transaction read

The package imports no runtime, no agent framework and no application:
an application declares its tools and variants with it, and a thin
adapter per host turns a ToolSpec into that host's tool. See README.md.
"""

from ._check import check_observation
from ._hooks import ToolCall, add_listener, digest
from ._spec import ToolSpec, derive
from ._variant import Variant

__all__ = [
    "ToolCall",
    "ToolSpec",
    "Variant",
    "add_listener",
    "check_observation",
    "derive",
    "digest",
]
