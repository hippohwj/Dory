"""toolspec: tools as data, and observation reduction declared on them.

    ToolSpec           a tool: name, description, input and output JSON
                       Schema, read-only flag, fn(session, **args)
    derive             a tool that runs a raw one and returns a projection
                       of its result, under the raw tool's name
    Variant            the tools a run uses, such as raw or reduced
    add_listener       hooks: each call's raw and returned digests
    check_observation  an observation against the projection of the raw
                       value the committing transaction read
    Observed           a tool's declared result, and its calls reduced as
                       the model asks: observe, bind, {"$ref"},
                       {"$expr"} (views and handles)
    inspect_handles    expressions over handles, for an inspect tool
    render             a reply's {{...}} filled in from the handles
    reply_problem      why a reply's {{...}} names no handle it may, before
                       the values are there
    handle_refs        the handle IDs a tool's result shows
    request_environment
                       handles for a request run without Dory
    toolspec.reduction the predicates and variables of a tool's annotation,
                       @db_step(predicate=, bind=), for the adapters
    OBSERVATION_RULES  what an agent's instructions say about them
    VOLATILE_NOTE      what a volatile field reads as in a call without observe

The package imports no runtime, no agent framework and no application:
an application declares its tools and variants with it, and a thin
adapter per host turns a ToolSpec into that host's tool. See README.md.
"""

from ._check import check_observation
from ._expression import EvaluationError, ExpressionError
from ._hooks import ToolCall, add_listener, digest
from ._observed import (
    OBSERVATION_RULES,
    VOLATILE_NOTE,
    ObservationError,
    Observed,
    RenderError,
    RequestEnvironment,
    StepEnvironment,
    ToolInputError,
    current_environment,
    handle_refs,
    inspect_handles,
    render,
    reply_problem,
    request_environment,
)
from ._spec import ToolSpec, derive
from ._variant import Variant

__all__ = [
    "OBSERVATION_RULES",
    "VOLATILE_NOTE",
    "EvaluationError",
    "ExpressionError",
    "ObservationError",
    "Observed",
    "RenderError",
    "RequestEnvironment",
    "StepEnvironment",
    "ToolCall",
    "ToolInputError",
    "ToolSpec",
    "Variant",
    "add_listener",
    "check_observation",
    "current_environment",
    "derive",
    "digest",
    "handle_refs",
    "inspect_handles",
    "render",
    "reply_problem",
    "request_environment",
]
