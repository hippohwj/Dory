"""The version of an @DBOS.step(dory=True) function that declares none: a
digest of its code (_dory_adapter.py). It marks what the step's arguments do
not show, the prompt, the model or the logic behind the function, so that a
recovery does not take a result that another version of the code recorded.
"""

from __future__ import annotations

import functools
import hashlib
import inspect
import types
from typing import Any, Callable, Optional

_PLAIN = (str, bytes, int, float, complex, bool, type(None))


def code_version(fn: Callable[..., Any]) -> str:
    """A digest of the function's bytecode, the constants in it (prompt
    strings among them), the names it uses and its plain default arguments.

    It changes when the function's code changes, and with the Python
    version, but not when the function moves, a local variable is renamed or
    a comment changes. It cannot see what lies outside the function: a
    prompt in a module constant or a file, a model chosen by configuration,
    a helper the function calls. A step that depends on such things should
    declare a version."""
    target = inspect.unwrap(getattr(fn, "__func__", fn))
    while isinstance(target, functools.partial):
        target = target.func
    code = getattr(target, "__code__", None)
    if code is None:
        return f"name:{_digest(getattr(target, '__qualname__', type(target).__qualname__))}"
    return f"code:{_digest(_shape(code), _defaults(target))}"


def _shape(value: Any) -> Any:
    if isinstance(value, types.CodeType):
        return ("code", value.co_code, value.co_names, tuple(_shape(c) for c in value.co_consts))
    if isinstance(value, frozenset):
        # Set constants iterate in hash order, which differs between processes.
        return ("frozenset", tuple(sorted((_shape(v) for v in value), key=repr)))
    if isinstance(value, tuple):
        return tuple(_shape(v) for v in value)
    return value


def _defaults(fn: Any) -> Any:
    def plain(value: Any) -> Any:
        if isinstance(value, _PLAIN):
            return value
        if isinstance(value, tuple):
            return tuple(plain(v) for v in value)
        return type(value).__qualname__

    positional: Optional[tuple[Any, ...]] = getattr(fn, "__defaults__", None)
    keyword: Optional[dict[str, Any]] = getattr(fn, "__kwdefaults__", None)
    return (
        plain(positional or ()),
        tuple(sorted((k, plain(v)) for k, v in (keyword or {}).items())),
    )


def _digest(*parts: Any) -> str:
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:16]
