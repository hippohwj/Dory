"""Operations on step results that keep their lineage (design §3.1).

Code that computes on step results makes new values, which carry no lineage
(_origins.py): a step called with them does not get the steps they came
from as parents. Dory's operations compute the same values and record them
as coming from the steps of their inputs, as an RDD's transformations do:

    @dory.op
    def apply_cap(proposal, total, decision):
        allowed = max(0, CAP_CENTS - (total - proposal["amount_cents"]))
        return min(decision["amount_cents"], allowed)

    amount = apply_cap(proposal, total, decision)  # from propose, read, review
    adjust_refund(wid, amount)                     # their steps are its parents

    amount = dory.min(decision["amount_cents"], allowed)  # one operation alone

An operation is not a step: it has no memo entry and no budget, and every
run of the workflow function computes it again. Its function must be pure:
its result depends only on its arguments. Outside a Dory workflow, and in a
step function, an operation is a plain call.

The ready-made operations are those of the builtins and of the operator
module of the same names, and format and join of str.
"""

from __future__ import annotations

import builtins
import functools
import inspect
import operator
from typing import Any, Callable, TypeVar

from ._attempt import current_attempt

F = TypeVar("F", bound=Callable[..., Any])


def op(fn: F) -> F:
    """Make fn, a pure function, an operation: its result is recorded as
    coming from the steps of its arguments."""
    if inspect.iscoroutinefunction(fn):
        raise TypeError(f"{fn.__qualname__}: an operation is a sync function")

    @functools.wraps(fn)
    def operation(*args: Any, **kwargs: Any) -> Any:
        attempt = current_attempt()
        if attempt is None:
            return fn(*args, **kwargs)
        return attempt.run_op(fn, args, kwargs)

    return operation  # type: ignore[return-value]


def _format(template: str, /, *args: Any, **kwargs: Any) -> str:
    """template.format(*args, **kwargs)."""
    return template.format(*args, **kwargs)


def _join(separator: str, items: Any) -> str:
    """separator.join(items)."""
    return separator.join(items)


_format.__name__ = _format.__qualname__ = "format"
_join.__name__ = _join.__qualname__ = "join"

abs = op(builtins.abs)
divmod = op(builtins.divmod)
float = op(builtins.float)
int = op(builtins.int)
len = op(builtins.len)
max = op(builtins.max)
min = op(builtins.min)
pow = op(builtins.pow)
round = op(builtins.round)
sorted = op(builtins.sorted)
str = op(builtins.str)
sum = op(builtins.sum)

add = op(operator.add)
floordiv = op(operator.floordiv)
mod = op(operator.mod)
mul = op(operator.mul)
neg = op(operator.neg)
sub = op(operator.sub)
truediv = op(operator.truediv)

format = op(_format)
join = op(_join)

# The names dory exports from this module.
OPERATIONS = (
    "abs", "add", "divmod", "float", "floordiv", "format", "int", "join", "len",
    "max", "min", "mod", "mul", "neg", "pow", "round", "sorted", "str", "sub",
    "sum", "truediv",
)
