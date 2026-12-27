"""Dory's interface: the paper's three operations (Section 6.1).

    dory = Dory(engine, K=100)
    dory.run(input, call)           the workflow as a whole: Run(f, x, K) of
                                    Algorithm 1, call being f and input x
    dory.data_call(args, call)      one Data call
    dory.reason_call(request, call) one Reason call

Each takes its input and a callback, the closure that does the actual work:
run's is invoked on a copy of the input, the other two take no arguments. The
core invokes it when and where the protocol requires, or returns a recorded
result without invoking it. So every decision of the protocol is the core's,
and it opens all transactions. run and reason_call are awaited when their
callback is async: a coroutine function, or anything that returns an
awaitable, such as a lambda around an async call. An adapter wraps a
framework's run loop, model calls and database tools into the three; an agent
written without a framework calls them directly.

The workflow function is run several times, outside V and in it, and must be
what the paper assumes: its code is deterministic given what the calls return (A1), it reads
and writes shared state only through data_call (A2), and an LLM's response
depends on the request alone (A3). In V its own code, the glue between the
calls, runs only when a Data call returned something else than outside V.

Beside them, for adapters:

    current()                       None outside a Dory workflow; .in_v says
                                    whether the code runs in V
    refuse(what)                    the workflow function did what it cannot do
                                    under Dory: the workflow fails

and inside a Data call:

    bind, bound, variables          values kept in the transaction for its
                                    later Data calls, not returned
                                    (_variables.py); data_call_number
    sql_session()                   the transaction as a SQLAlchemy session
                                    (_sessions.py)
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import inspect
import threading
import time
from collections.abc import Callable
from typing import Any, Optional

import sqlalchemy as sa

from . import _variables
from ._codec import Canonicalizer, TaggedJsonCodec, projector
from ._config import DoryConfig
from ._databases import open_binding
from ._errors import DoryError, Reason, ReturnedAwaitable
from ._function import FunctionRun, current_run, refuse
from ._protocol import Workflow, logger, run
from ._types import Callback, Current, Step


class Dory:
    """Dory on one business database: engine is the application's engine for
    it, or its URL. Dory makes connections of its own from that URL. The
    settings are DoryConfig's (_config.py). Dory has no tables of its own."""

    def __init__(self, engine: Any, **settings: Any) -> None:
        if "database_url" in settings:
            raise TypeError("Dory(engine, database_url=...): the database is the engine's")
        database_url = _database_url(engine)
        self.config = DoryConfig.from_settings({**settings, "database_url": database_url})
        self.canon = Canonicalizer(
            TaggedJsonCodec(),
            projector,
            max_input_bytes=self.config.max_input_bytes,
            max_result_bytes=self.config.max_result_bytes,
        )
        self._db = open_binding(self.config, self.canon)
        self.engine = self._db.engine
        places = self.config.max_concurrent_validates
        self._places = None if places is None else threading.BoundedSemaphore(places)

    def run(
        self,
        input: Any,
        call: Callable[[Any], Any],
        *,
        finish: Optional[Callable[[Any], Any]] = None,
        step: Optional[Step] = None,
        name: Optional[str] = None,
    ) -> Any:
        """Run(input): invoke call, the workflow function, on input as one Dory
        workflow, and return what it returned in the V that committed; for an
        async call a coroutine that returns it. call runs several times, each
        time on a new copy of input. An exception it raises in V rolls V back
        and is raised here; DoryError says that Dory ended the workflow
        (Reason). Either way nothing the workflow wrote was published.

        For the adapters, and Once:

        finish  the workflow function's last part, for V only: called with what
                call returned, before V commits, and what it returns is the
                workflow's output. It may make Data calls. It runs in every V,
                also in one that skips the glue code, and must leave its
                argument as it is. It is sync
        step    a durable framework's step (_types.Step): every call that
                executes outside V goes through it, so that an execution after
                a crash gets the results of the calls that had completed
        name    what the log calls this run; without it the callback's name"""
        name = name or _name(call, "workflow")
        if not inspect.iscoroutinefunction(call):
            try:
                return self._run(input, call, finish, step, name, None)
            except ReturnedAwaitable as found:
                # A lambda around an async function: begin again, on the loop.
                if inspect.iscoroutine(found.value):
                    found.value.close()
        return self._run_async(input, call, finish, step, name)

    def data_call(self, args: Any, call: Callback, *, name: Optional[str] = None) -> Any:
        """Data(args): invoke call and return its result. args is the call's
        input, which the core compares; call is the closure that runs the
        application's function on it, and takes no arguments. The SQLAlchemy
        sessions the function opens on Dory's database run in the transaction
        the protocol chose, a private one or V, where its own commit and
        rollback only end a savepoint. call runs more than once: it touches
        nothing but the database, given the database it does the same each
        time, and what it closes over stays as it is. Raises DataCallError when
        the database, or call itself, raised an error.

        name says which call this is, in the log and beside args when two
        calls are compared; without it the callback's name."""
        name = name or _name(call, "data_call")
        return self._current(name).data_call(args, call, name)

    def reason_call(self, request: Any, call: Callback, *, name: Optional[str] = None) -> Any:
        """Reason(request): invoke call and return its response, or, in V,
        return the response recorded for this request. request is the complete
        request to the model: what is not in it, V does not check. call is the
        closure that sends it, and takes no arguments. When it is async this
        returns a coroutine; an async workflow function may make such calls in
        parallel. Raises ReasonCallError when call raised an error; to try such
        a call again, wrap it with dory.retrying."""
        name = name or _name(call, "reason_call")
        return self._current(name).reason_call(request, call, name)

    def __deepcopy__(self, memo: dict[int, Any]) -> Dory:
        """Every run of f gets its own copy of the arguments; what in them
        holds this Dory, such as an adapter's object, goes on holding it."""
        return self

    def close(self) -> None:
        """Close Dory's connections to the business database."""
        self._db.dispose()

    async def _run_async(
        self,
        input: Any,
        call: Callable[[Any], Any],
        finish: Optional[Callable[[Any], Any]],
        step: Optional[Step],
        name: str,
    ) -> Any:
        """Outside V call runs on this event loop; what blocks, the database and
        V, runs in a thread of its own (_function.py)."""
        loop = asyncio.get_running_loop()
        done: asyncio.Future[Any] = loop.create_future()

        def settle(result: Any, exc: Optional[BaseException]) -> None:
            if done.cancelled():
                return
            if exc is not None:
                done.set_exception(exc)
            else:
                done.set_result(result)

        def execute() -> None:
            try:
                result = self._run(input, call, finish, step, name, loop)
            except BaseException as exc:
                loop.call_soon_threadsafe(settle, None, exc)
            else:
                loop.call_soon_threadsafe(settle, result, None)

        context = contextvars.copy_context()
        threading.Thread(target=context.run, args=(execute,), name=f"dory-{name}", daemon=True).start()
        return await done

    def _run(
        self,
        input: Any,
        call: Callable[[Any], Any],
        finish: Optional[Callable[[Any], Any]],
        step: Optional[Step],
        name: str,
        loop: Optional[asyncio.AbstractEventLoop],
    ) -> Any:
        if current_run() is not None:
            refuse("a Dory workflow")
        ends_at = time.monotonic() + self.config.deadline_seconds
        try:
            return run(
                Workflow(
                    name, input, call, step, loop,
                    self._db, self.canon, self.config, self._places, ends_at, finish,
                )
            )
        except ReturnedAwaitable:
            raise
        except BaseException as exc:
            logger.debug(f"Dory {name} fails: {type(exc).__name__}: {exc}")
            raise

    def _current(self, what: str) -> FunctionRun:
        run = current_run()
        if run is None:
            raise DoryError(Reason.UNSUPPORTED, f"{what} outside a Dory workflow")
        if run.workflow.db is not self._db:
            run.refuse(f"{what}: a call of another Dory")
        return run


def _name(call: Callable[..., Any], otherwise: str) -> str:
    """The callback's own name; a lambda has none."""
    while isinstance(call, functools.partial):
        call = call.func
    name = str(getattr(call, "__name__", type(call).__name__))
    return otherwise if name == "<lambda>" else name


def _database_url(engine: Any) -> str:
    """The URL of the application's database, password and all: Dory makes
    its own connections to it."""
    url = getattr(engine, "url", engine)
    if not isinstance(url, (str, sa.engine.URL)):
        raise TypeError("Dory(engine) takes the engine, or the URL, of the business database")
    return sa.make_url(url).render_as_string(hide_password=False)


def current() -> Optional[Current]:
    run = current_run()
    return None if run is None else Current(run.in_v)


# --- in a Data call -----------------------------------------------------------


def bind(name: str, value: Any) -> None:
    """Keep value under this name in the call's transaction, for its later
    Data calls. It takes effect when the call ends with a result and is
    dropped when the call fails. A name that is bound already raises
    VariableError, the call's error."""
    _scope("bind").bind(name, value)


def bound(name: str) -> Any:
    """The value an earlier Data call of this transaction, or this call, bound
    under name. A name that is not bound raises VariableError."""
    return _scope("bound").bound(name)


def variables() -> list[str]:
    """The names that are bound now, sorted."""
    return _scope("variables").names()


def data_call_number() -> int:
    """This call's number in the run: 1 for the first Data call, Reason calls
    not counted. The same in every run."""
    number = _scope("data_call_number").number
    assert number is not None
    return number


def _scope(what: str) -> _variables.CallScope:
    scope = _variables.current()
    if scope is None:
        refuse(f"{what} outside a Data call")
    return scope
