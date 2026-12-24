"""Progress (§8.6): whether anyone committed on the business database since
a snapshot. It tells why validate failed, without parsing SQL:

    a validate failed and others committed since      contention: the others
                                                       made progress, so wait
                                                       for the next turn and
                                                       validate again
    a db step's result changed a compute step's        the step is not
        request and nothing was committed since        deterministic:
        it read                                        NONDETERMINISTIC_STEP
    validate keeps failing and nothing is committed    STALLED
        for progress_stall_seconds

A db step's result that changes no request is no failure, whatever made it
change. A request that changes although every step before it gave the same
result needs no question to the database: the workflow function is not
deterministic (NONDETERMINISTIC_WORKFLOW; Attempt._explain).

Every business transaction Dory opens on PostgreSQL takes a snapshot
(pg_current_snapshot()) when it begins: a db step outside V remembers the
snapshot it read on, V the one it validates on. A transaction committed
since a snapshot if it was in progress or not yet started then (in the
snapshot's xip list, or at or past its xmax) and is committed now
(pg_xact_status). Dory's own bookkeeping, the workflow status updates of
this process, is not progress and is left out; other processes' bookkeeping
counts.

On SQL Server (_mssql.py) the snapshot is the database's Change Tracking
version, read when the transaction begins: a larger version later means that
a transaction that changed a tracked table committed since. dory_meta's
table is not tracked, so no bookkeeping, of this process or another, counts
there. It holds for the lock-based isolation levels Dory uses; why is in
_mssql.py.

SQLite has no snapshots: there Dory counts instead (at most 15 validates, 3
deviations that a step's result made). So does SQL Server with Change
Tracking off.
"""

from __future__ import annotations

import threading
from collections import deque

VALIDATIONS_WITHOUT_PROGRESS = 15
DEVIATIONS_WITHOUT_PROGRESS = 3

SNAPSHOT = "SELECT pg_current_snapshot()::text"
OWN_XID = "SELECT pg_current_xact_id_if_assigned()::text"
COMMITTED_SINCE = """
SELECT EXISTS (
    SELECT 1 FROM pg_snapshot_xip(CAST(:snapshot AS pg_snapshot)) AS x(xid)
    WHERE pg_xact_status(x.xid) = 'committed'
      AND NOT (x.xid::text::bigint = ANY(CAST(:own AS bigint[])))
) OR EXISTS (
    SELECT 1 FROM generate_series(
        pg_snapshot_xmax(CAST(:snapshot AS pg_snapshot))::text::bigint,
        pg_snapshot_xmax(pg_current_snapshot())::text::bigint - 1) AS g(n)
    WHERE pg_xact_status(g.n::text::xid8) = 'committed'
      AND NOT (g.n = ANY(CAST(:own AS bigint[])))
)
"""


class OwnTransactions:
    """The IDs of the transactions in which this process updated workflow
    status: Dory's bookkeeping, which is not progress. The recent ones are
    enough, since they are compared only with recent snapshots."""

    def __init__(self, keep: int = 4096) -> None:
        self._lock = threading.Lock()
        self._xids: deque[int] = deque(maxlen=keep)

    def add(self, xid: int) -> None:
        with self._lock:
            self._xids.append(xid)

    def recent(self) -> list[int]:
        with self._lock:
            return list(self._xids)
