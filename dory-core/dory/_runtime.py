"""Dory's interface.

    dory = Dory(database_url, K=100)
    dory.run(f, args, kwargs)       Algorithm 1's Run(f, x, K); run_async for
                                    an async function

    data_call(name, sql, input)     the two calls f makes to what is outside
    reason_call(name, llm, request) it: the business database, and an LLM

    current()                       None outside a Dory workflow; .in_v says
                                    whether f runs in V
    refuse(what)                    f did what it cannot do under Dory: the
                                    workflow fails

These hold for any agent, whether its code fixes the order of the calls (a
workflow) or the model chooses them (a ReAct loop): Dory sees only the calls.
f is run several times, outside V and inside it, and must be what the paper
assumes: its code is deterministic given what the calls return, it reads and
writes shared state only through data_call, and an LLM's response depends on
the request alone.

Inside a Data call's SQL function, a value can be kept for the later Data
calls of the same transaction without being returned (_handles.py): bind,
bound, handle_ids, and data_call_number to build handle IDs from.
"""

from __future__ import annotations

import asyncio
import contextvars
import threading
import time
from collections.abc import Callable
from typing import Any, NoReturn, Optional

from . import _handles as handles
from ._binding import DatabaseBinding, business_engine
from ._codec import Canonicalizer, TaggedJsonCodec, projector
from ._config import DoryConfig
from ._errors import DoryError, Reason
from ._function import FunctionRun, current_run
from ._protocol import Workflow, logger, run
from ._types import Current, Llm, Sql, Step


class Dory:
    """Dory on one business database. The settings are DoryConfig's
    (_config.py); its tables, if any, are the application's: Dory has none."""

    def __init__(self, database_url: str, **settings: Any) -> None:
        self.config = DoryConfig.from_settings({**settings, "database_url": database_url})
        self.canon = Canonicalizer(
            TaggedJsonCodec(),
            projector,
            max_input_bytes=self.config.max_input_bytes,
            max_result_bytes=self.config.max_result_bytes,
        )
        self.engine = business_engine(database_url, self.config.engine_kwargs)
        self._db = DatabaseBinding(self.config, self.engine, self.canon)
        places = self.config.max_concurrent_validates
        self._places = None if places is None else threading.BoundedSemaphore(places)

    def run(
        self,
        f: Callable[..., Any],
        args: tuple[Any, ...] = (),
        kwargs: Optional[dict[str, Any]] = None,
        *,
        finish: Optional[Callable[[Any], Any]] = None,
        step: Optional[Step] = None,
        name: Optional[str] = None,
    ) -> Any:
        """Run f(*args, **kwargs) as one Dory workflow and return what it
        returned in the V that committed. An exception f raises in V rolls V
        back and is raised here; DoryError says that Dory ended the workflow
        (Reason). Either way nothing f wrote was published.

        finish f's last part, for V only: called with what f returned, before
               V commits, and what it returns is the workflow's output. It may
               make Data calls. It runs again in every V and must leave its
               argument as it is
        step   a durable framework's step (_types.Step): every call that
               executes outside V goes through it, so that an execution after
               a crash gets the results of the calls that had completed
        name   what the log calls this run; f's name without it"""
        return self._run(f, args, kwargs, finish, step, name, None)

    async def run_async(
        self,
        f: Callable[..., Any],
        args: tuple[Any, ...] = (),
        kwargs: Optional[dict[str, Any]] = None,
        *,
        finish: Optional[Callable[[Any], Any]] = None,
        step: Optional[Step] = None,
        name: Optional[str] = None,
    ) -> Any:
        """run for an async f, which may make async Reason calls in parallel;
        finish is sync. Outside V f runs on this event loop; what blocks, the database and V,
        runs in a thread of its own (_function.py)."""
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
                result = self._run(f, args, kwargs, finish, step, name, loop)
            except BaseException as exc:
                loop.call_soon_threadsafe(settle, None, exc)
            else:
                loop.call_soon_threadsafe(settle, result, None)

        context = contextvars.copy_context()
        threading.Thread(
            target=context.run, args=(execute,), name=f"dory-{name or 'run'}", daemon=True
        ).start()
        return await done

    def _run(
        self,
        f: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: Optional[dict[str, Any]],
        finish: Optional[Callable[[Any], Any]],
        step: Optional[Step],
        name: Optional[str],
        loop: Optional[asyncio.AbstractEventLoop],
    ) -> Any:
        if current_run() is not None:
            refuse("a Dory workflow")
        name = name or getattr(f, "__name__", type(f).__name__)
        ends_at = time.monotonic() + self.config.deadline_seconds
        try:
            return run(
                Workflow(
                    name, f, args, kwargs or {}, step, loop,
                    self._db, self.canon, self.config, self._places, ends_at, finish,
                )
            )
        except BaseException as exc:
            logger.debug(f"Dory {name} fails: {type(exc).__name__}: {exc}")
            raise

    def close(self) -> None:
        """Close Dory's connections to the business database."""
        self._db.dispose()


# --- in the workflow function -------------------------------------------------


def data_call(name: str, sql: Sql, input: Any = None) -> Any:
    """Data(name, input): run sql(session, input) on the business database
    and return its result. session is a SQLAlchemy session that Dory
    controls: V's, or one of a private transaction that is rolled back. sql
    is SQL with the code between its statements, like a stored procedure:
    given the database and input it returns the same, and it touches nothing
    else. It runs more than once. Raises DataCallError when the database, or
    sql itself, raised an error."""
    return _current(name).data_call(name, sql, input)


def reason_call(name: str, llm: Llm, request: Any) -> Any:
    """Reason(request): return llm(request), or, in V, the response recorded
    for this request. request is the complete request to the model: what is
    not in it, V does not check. For an async llm this returns a coroutine.
    Raises ReasonCallError when llm raised an error; to try such a call
    again, wrap llm with dory.retrying."""
    return _current(name).reason_call(name, llm, request)


def current() -> Optional[Current]:
    run = current_run()
    return None if run is None else Current(run.in_v)


def refuse(what: str) -> NoReturn:
    """Raise DoryError UNSUPPORTED. In a Dory workflow that ends it, also
    when the function catches the error."""
    _current(what).refuse(what)


def _current(what: str) -> FunctionRun:
    run = current_run()
    if run is None:
        raise DoryError(Reason.UNSUPPORTED, f"{what} outside a Dory workflow")
    return run


# --- in a Data call's SQL function --------------------------------------------


def bind(handle_id: str, value: Any) -> None:
    """Keep value under handle_id in the call's transaction, for its later
    Data calls. It takes effect when the call ends with a result and is
    dropped when the call fails. An ID that is bound already raises
    HandleError, the call's error."""
    _scope("bind").bind(handle_id, value)


def bound(handle_id: str) -> Any:
    """The value an earlier Data call of this transaction, or this call, bound
    under handle_id. An ID that is not bound raises HandleError."""
    return _scope("bound").bound(handle_id)


def handle_ids() -> list[str]:
    """The IDs that are bound now, sorted."""
    return _scope("handle_ids").ids()


def data_call_number() -> int:
    """This call's number in the run: 1 for the first Data call, Reason calls
    not counted. The same in every run, and so a handle ID built from it."""
    number = _scope("data_call_number").number
    assert number is not None
    return number


def _scope(what: str) -> handles.CallScope:
    scope = handles.current()
    if scope is None:
        refuse(f"{what} outside a Data call")
    return scope
