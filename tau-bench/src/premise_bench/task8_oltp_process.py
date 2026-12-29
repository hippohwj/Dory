"""
The open loop's OLTP transactions (task8_hybrid_ol) sent by a process of
their own, beside the process that runs the requests. In one process both
share its interpreter lock, about one core: at some 1500 transactions a
second and 60 requests a minute it is full, and what the OLTP transactions
then complete is the client's limit, not the database's.

ProcessRunner stands in for task8_hybrid_ol's runner in open_workers. The
runner itself is the same (make_oltp: its streams, rows, connections and
transactions) and runs in the child, this module as a program. The parent
sends a job and the calls (prepare, start, wait_arrivals, stop) as pickles
on the child's standard input, one answer each on its standard output;
what the child prints goes to standard error. Both processes read the one
monotonic clock of the machine, so the release is the same moment in both.
The requests stay in the one process that runs them.

TASK8_HYBRID_OL_OLTP_PROCESS=1 (task8_hybrid_ol.install) asks for it.
"""

from __future__ import annotations

import os
import pickle
import subprocess
import sys
import traceback
from typing import Any, BinaryIO

from premise_bench import task8_common as common
from premise_bench import task8_hybrid_ol as hybrid_ol

MODULE = "premise_bench.task8_oltp_process"


def send(stream: BinaryIO, message: Any) -> None:
    pickle.dump(message, stream, protocol=pickle.HIGHEST_PROTOCOL)
    stream.flush()


class _Engine:
    """The runner's engine is the child's, which disposes of it at the end; there is none here."""

    def dispose(self) -> None:
        pass


class ProcessRunner:
    """The run's OLTP runner in a process of its own: connected and waiting for start() once it is made."""

    def __init__(self, manifest: dict[str, Any], spec: dict[str, Any], loop: str, procedures: bool = False) -> None:
        if hybrid_ol.check_loop(loop) != "open":
            raise ValueError("a process of their own is for the open loop's OLTP transactions")
        self.until: float | None = None
        self.engine = _Engine()
        self._outcome: dict[str, Any] | None = None
        self._stopped = False
        self._child = subprocess.Popen(
            [sys.executable, "-m", MODULE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=dict(os.environ)
        )
        try:
            self._ask("prepare", {
                "manifest": manifest, "spec": spec, "loop": loop, "procedures": procedures,
                "database": common.TASK8_DATABASE, "reasoning_seconds": common.REASONING_SECONDS,
            })
        except BaseException:
            self._child.kill()
            self._child.wait()
            raise

    def _ask(self, name: str, argument: Any = None) -> Any:
        assert self._child.stdin is not None and self._child.stdout is not None
        try:
            send(self._child.stdin, (name, argument))
            kind, value = pickle.load(self._child.stdout)
        except (OSError, EOFError) as e:
            raise RuntimeError(f"the OLTP transactions' process ended at {name} (exit {self._child.poll()})") from e
        if kind == "error":
            raise RuntimeError(f"the OLTP transactions' process, {name}: {value}")
        return value

    def start(self, at: float) -> None:
        self._ask("start", {"at": at, "until": self.until})

    def wait_arrivals(self) -> None:
        self._ask("wait_arrivals")

    def stop(self) -> None:
        """No more arrivals; the running transactions complete. The outcome is then here, and the process has ended."""

        if self._stopped:
            return
        self._stopped = True
        try:
            self._outcome = self._ask("stop")
        finally:
            assert self._child.stdin is not None and self._child.stdout is not None
            self._child.stdin.close()
            self._child.stdout.close()
            try:
                self._child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self._child.kill()
                self._child.wait()

    def outcome(self) -> dict[str, Any]:
        """task8_hybrid_ol.oltp_outcome of the stopped runner."""

        if self._outcome is None:
            raise RuntimeError("the OLTP transactions' process gave no outcome")
        return dict(self._outcome)


# ============================================================
# The child
# ============================================================

def serve(commands: BinaryIO, answers: BinaryIO) -> None:
    """Answer the parent's calls until stop, or until it is gone (the end of commands): then stop too."""

    runner: Any = None
    job: dict[str, Any] = {}
    ended = False

    def end() -> None:
        nonlocal ended
        if runner is not None and not ended:
            ended = True
            try:
                runner.stop()
            finally:
                runner.engine.dispose()

    try:
        while True:
            try:
                name, argument = pickle.load(commands)
            except EOFError:
                return
            try:
                value = None
                if name == "prepare":
                    job = argument
                    if job["database"] != common.TASK8_DATABASE:
                        raise RuntimeError(f"its database is {common.TASK8_DATABASE}, not {job['database']}")
                    runner = hybrid_ol.make_oltp(
                        job["manifest"], job["spec"], job["loop"], **({"procedures": True} if job["procedures"] else {})
                    )
                elif name == "start":
                    runner.until = argument["until"]
                    runner.start(at=argument["at"])
                elif name == "wait_arrivals":
                    runner.wait_arrivals()
                elif name == "stop":
                    end()
                    value = hybrid_ol.oltp_outcome(runner, job["loop"], job["reasoning_seconds"])
                else:
                    raise ValueError(f"no call {name!r}")
            except Exception:
                send(answers, ("error", traceback.format_exc()))
            else:
                send(answers, ("ok", value))
            if name == "stop":
                return
    finally:
        end()


def main() -> None:
    answers = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())  # b_oltp's reports: the parent's log, not its answers
    serve(sys.stdin.buffer, answers)


if __name__ == "__main__":
    main()
