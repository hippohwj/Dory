"""One run of the workflow function, from the top (FunctionRun).

Speculate and Repair run it outside V and Validate runs it in V
(_protocol.py); this module is what the three share. It gives each external
call the function makes its position, gets the call's result from the
subclass, and writes both into the run's trace.

A run ends early when one of its calls raises something other than the
call's own error: a DoryError, a signal such as a deviation, or an error of
the framework's step. That ends it even when the function catches it: every
later call of the run raises it again, and run() raises it at the end.

Async functions. Outside V an async function runs on its caller's event loop,
while the execution waits for it in a thread of its own (Dory.run). In
V it runs on an event loop of its own in the execution's thread, where V's
SQL runs: a statement that waits for a lock holds up no other workflow, such
as the one that has the lock.

Its async Reason calls may run in parallel. A call gets its position when it
starts, and asyncio starts the tasks of asyncio.gather or a TaskGroup in the
order they were created, so the members of a group are numbered alike in
every run. A recorded result is there at once, so it is handed out only when
as many calls have started as had when the call returned before (_in_turn):
the calls after a member then come in the same order again. Data calls are
sync: they run one at a time, in the order of their positions. A run ends
when the function has returned and every call it started has finished.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import inspect
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, NoReturn, Optional

from ._errors import DataCallError, DoryError, Reason, ReasonCallError, ReturnedAwaitable
from ._trace import Entry, Trace
from ._types import Call, Callback, CallKind, Result

if TYPE_CHECKING:
    from ._protocol import Workflow

# How long a recorded result waits for its turn while no call starts (_in_turn).
SETTLE_SECONDS = 0.1

# The run of the workflow function in this context.
_run: ContextVar[Optional[FunctionRun]] = ContextVar("dory_run", default=None)

# The call whose callback runs in this context.
_executing: ContextVar[Optional[Call]] = ContextVar("dory_executing", default=None)


def current_run() -> Optional[FunctionRun]:
    return _run.get()


def executing_call() -> Optional[Call]:
    return _executing.get()


def refuse(what: str) -> NoReturn:
    """Raise DoryError UNSUPPORTED. In a Dory workflow that ends it, also
    when the function catches the error."""
    run = _run.get()
    if run is None:
        raise DoryError(Reason.UNSUPPORTED, f"{what} outside a Dory workflow")
    run.refuse(what)


@contextmanager
def executing(call: Call) -> Iterator[None]:
    """Around a call's callback."""
    token = _executing.set(call)
    try:
        yield
    finally:
        _executing.reset(token)


class FunctionRun:
    phase: str  # for the log
    in_v = False

    def __init__(self, workflow: Workflow) -> None:
        self.workflow = workflow
        self.trace = Trace()  # the calls of this run
        self._started = 0  # calls started so far: the next one's position
        self._data_calls = 0
        self._open = False  # the function is running: calls are accepted
        self._thread: Optional[int] = None  # the thread the function runs on
        self._in_flight: set[asyncio.Future[None]] = set()  # async calls not finished
        # By position: what a callback returned that turned out to be async.
        self._awaiting: dict[int, Any] = {}
        self._ending: Optional[BaseException] = None  # what ends the run (module text)

    # --- where a call's result comes from: the subclasses decide -------------

    def _recorded(self, call: Call) -> Optional[Entry]:
        """The entry whose result the call takes, or None: execute it."""
        raise NotImplementedError

    def _execute(self, call: Call) -> Result:
        raise NotImplementedError

    async def _execute_async(self, call: Call) -> Result:
        raise NotImplementedError

    def _no_result(self, position: int) -> NoReturn:
        """The entry _recorded gave is of a call that was cancelled, and this
        one is not."""
        raise NotImplementedError

    # --- the calls the function makes ------------------------------------------

    def data_call(self, args: Any, call: Callback, name: str) -> Any:
        return self._call(CallKind.DATA, name, call, args)

    def reason_call(self, request: Any, call: Callback, name: str) -> Any:
        """The response, or for an async callback a coroutine that returns it."""
        if inspect.iscoroutinefunction(call):
            return self._call_async(name, call, request)
        return self._call(CallKind.REASON, name, call, request)

    def _call(self, kind: CallKind, name: str, callback: Callback, input: Any) -> Any:
        """A call whose callback is no coroutine function. It may be async all
        the same, as a lambda around an async call is: it shows when the
        callback is invoked, and the trace remembers it for the runs that take
        the result."""
        with self._ends_run():
            call = self._arrive(kind, name, callback, input)
            entry = self._recorded(call)
            waits = entry is not None and entry.awaited
            if entry is None:
                try:
                    entry = Entry(call, self._execute(call))
                    waits = entry.awaited  # as a framework's step recorded it
                except ReturnedAwaitable as found:
                    self._awaiting[call.position], waits = found.value, True
            self.trace.add(entry or Entry(call, None))
        if waits:
            return self._answer(call, entry)
        assert entry is not None and entry.result is not None
        return self._hand(call, entry.result)

    async def _call_async(self, name: str, callback: Callback, request: Any) -> Any:
        with self._ends_run():
            call = self._arrive(CallKind.REASON, name, callback, request)
            entry = self._recorded(call)
            self.trace.add(entry or Entry(call, None))
        return await self._answer(call, entry)

    async def _answer(self, call: Call, entry: Optional[Entry]) -> Any:
        """The response of an async call that is in the trace: entry's, or,
        without one, the one its callback returns now."""
        i = call.position
        with self._ends_run():
            finished: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            self._in_flight.add(finished)
            try:
                if entry is None:
                    result = await self._execute_async(call)
                    overtaken = self._started - i - 1
                    result = dataclasses.replace(result, awaited=True, overtaken=overtaken)
                    self.trace.change(i, result=result)
                else:
                    await self._in_turn(i, entry.result)
                    assert entry.result is not None
                    result = entry.result
            except asyncio.CancelledError:
                # The function cancelled it, as asyncio.wait_for and a failing
                # TaskGroup do.
                self.trace.change(i, result=None, cancelled=True)
                raise
            finally:
                self._in_flight.discard(finished)
                finished.set_result(None)
        return self._hand(call, result)

    async def _in_turn(self, position: int, result: Optional[Result]) -> None:
        """Before an async call's recorded result is handed out: let as many
        calls start as had started when the call returned in the run it is
        taken from, so that what the function calls next is numbered as it
        was then. A call that was cancelled in that run (no result) waits to
        be cancelled again. Neither has to come: the function may go another
        way now. When no call has started for SETTLE_SECONDS the result is
        handed out, or there is none (_no_result)."""
        started, since = self._started, time.monotonic()
        while result is None or self._started - position - 1 < result.overtaken:
            idle = time.monotonic() - since
            if idle > SETTLE_SECONDS:
                if result is None:
                    self._no_result(position)
                return
            await asyncio.sleep(0 if idle < SETTLE_SECONDS / 10 else SETTLE_SECONDS / 100)
            if self._ending is not None:
                raise self._ending
            if self._started != started:
                started, since = self._started, time.monotonic()

    def _arrive(self, kind: CallKind, name: str, callback: Callback, input: Any) -> Call:
        """The function makes a call: check that it may, and number it."""
        inside = _executing.get()
        if inside is not None:
            raise DoryError(Reason.UNSUPPORTED, f"{name} called inside {inside.name}")
        if not self._open:
            raise DoryError(Reason.UNSUPPORTED, f"{name} called after the workflow function ended")
        if threading.get_ident() != self._thread:
            raise DoryError(
                Reason.UNSUPPORTED,
                f"{name} called from another thread than the workflow function's",
            )
        input_bytes = self.workflow.canon.input_bytes(input)
        position, self._started = self._started, self._started + 1
        if kind is CallKind.REASON:
            return Call(position, name, kind, input_bytes, callback)
        self._data_calls += 1
        return Call(position, name, kind, input_bytes, callback, self._data_calls)

    def _hand(self, call: Call, result: Result) -> Any:
        """What the call returns to the function: a new copy of the canonical
        result, or its error."""
        if result.error is not None:
            kind = DataCallError if call.kind is CallKind.DATA else ReasonCallError
            raise kind(result.error, str(call))
        assert result.output is not None
        return self.workflow.canon.decode(result.output)

    def refuse(self, what: str) -> NoReturn:
        with self._ends_run():
            raise DoryError(Reason.UNSUPPORTED, f"{what} inside a Dory workflow")
        raise AssertionError("unreachable")

    @contextmanager
    def _ends_run(self) -> Iterator[None]:
        """Around whatever ends the run when it raises (module text). That an
        async call is cancelled does not: the function did that."""
        if self._ending is not None:
            raise self._ending
        try:
            yield
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except BaseException as exc:
            if self._ending is None:
                self._ending = exc
            raise

    # --- running the function ---------------------------------------------------

    def run(self) -> tuple[Any, Optional[BaseException]]:
        """Run the function on a fresh copy of its input, and in V finish on
        what it returned. Returns the output, or the exception that was
        raised. What ended the run is raised, whatever the function made of
        it, and so is a DoryError. An async function has the workflow's event
        loop; one that turns out to be async only now raises
        ReturnedAwaitable."""
        w = self.workflow
        input = copy.deepcopy(w.input)
        if w.loop is not None:
            return self._ended(lambda: self._wait_for(input))
        return self._ended(lambda: self._here(lambda: self._finish(_plain(w.function(input)))))

    def _here(self, body: Callable[[], Any]) -> tuple[Any, Optional[BaseException]]:
        """body on this thread, as the workflow function."""
        self._thread, self._open = threading.get_ident(), True
        return body(), None

    def _finish(self, output: Any) -> Any:
        """The end of the function in V (Dory.run's finish)."""
        finish = self.workflow.finish
        return output if finish is None or not self.in_v else finish(output)

    def _ended(
        self, body: Callable[[], tuple[Any, Optional[BaseException]]]
    ) -> tuple[Any, Optional[BaseException]]:
        output: Any = None
        error: Optional[BaseException] = None
        token = _run.set(self)
        try:
            output, error = body()
        except Exception as exc:
            error = exc
        except BaseException:
            if self._ending is None:
                raise
        finally:
            self._open = False
            _run.reset(token)
        if self._ending is not None:
            raise self._ending
        if isinstance(error, DoryError):
            raise error
        return output, error

    def _wait_for(self, input: Any) -> tuple[Any, Optional[BaseException]]:
        """Run an async function and wait for it here: outside V on its
        caller's event loop, in V on one of its own in this thread. Its task
        copies this thread's context, with this run as the current one."""
        loop = self.workflow.loop
        assert loop is not None
        coro = self._on_loop(input)
        if self.in_v:
            return asyncio.run(coro)
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        while True:
            try:
                return future.result(timeout=1.0)
            except TimeoutError:
                if loop.is_closed():  # the run can no longer end
                    raise RuntimeError("the event loop of the workflow function closed") from None

    async def _on_loop(self, input: Any) -> tuple[Any, Optional[BaseException]]:
        self._thread, self._open = threading.get_ident(), True
        try:
            try:
                return self._finish(await self.workflow.function(input)), None
            finally:
                # Calls may still be running, as those that asyncio.gather
                # left when it raised.
                while self._in_flight:
                    await asyncio.wait(list(self._in_flight))
                self._open = False
        except (Exception, asyncio.CancelledError) as exc:
            return None, exc

    def event(self, action: str, call: Optional[Call] = None, detail: str = "") -> None:
        self.workflow.event(self.phase, action, call, detail)


def _plain(output: Any) -> Any:
    """What a function that was called as a sync one returned."""
    if inspect.isawaitable(output):
        raise ReturnedAwaitable(output)
    return output
