"""TrialWorkspace: unified branching interface for SC trial isolation.

Self-consistency wants N concurrent trials, each with an isolated view
of state (consistent reads + writes that don't leak to siblings).
This module defines the abstract interface; concrete subclasses
implement it via whatever mechanism the underlying DB provides.

Implementations:
  - DoltgresTrialWorkspace: explicit physical branch via dolt_branch()
  - CockroachTrialWorkspace: implicit branch via SERIALIZABLE transaction
                             with deferred commit (MVCC versions are the
                             "branch")

Lifecycle:
    ws.create_branch()                # prepare the isolated workspace
    ws.connect_branch()               # establish session on the branch
    ws.run_query(sql)+                # do work in isolation
    if is_winner: ws.merge_branch()   # persist writes to main
    ws.delete_branch()                # release resources, drop branch

The unified interface lets the experiment harness (08b) write one replay
loop that works against both backends. Adding a new backend (Neon,
Yugabyte, etc.) is just a new subclass.

Per-operation timings are recorded in `self.timings`:
    t_create_branch:   create_branch() wall time
    t_connect_branch:  connect_branch() wall time
    t_queries:         total run_query() time, summed across all calls
    t_merge_branch:    merge_branch() wall time (0 if not called)
    t_delete_branch:   delete_branch() wall time
"""
import os
import re
import time
from abc import ABC, abstractmethod
from typing import Optional

import psycopg2

try:
    import pymysql
except ImportError:                # TiDB backend is optional
    pymysql = None


# Postgres `UPDATE/DELETE ... RETURNING ...` is unsupported on MySQL/TiDB.
# It's the only dialect incompatibility in the captured corpus (236/239
# distinct statements run unmodified; the 3 exceptions are all RETURNING).
_RETURNING_RE = re.compile(r"\s+RETURNING\b.*$", re.IGNORECASE | re.DOTALL)


def adapt_sql_for_tidb(sql: str) -> str:
    """Adapt a Postgres-flavored captured statement for TiDB (MySQL dialect).

    Strips a trailing RETURNING clause. For the replay experiment the UPDATE's
    effect and timing are what matter, not the rows it returns, so dropping
    RETURNING is semantically harmless here.
    """
    return _RETURNING_RE.sub("", sql)


class TrialWorkspace(ABC):
    """Abstract per-trial branching workspace."""

    def __init__(self):
        self.timings = {
            "t_create_branch":  0.0,
            "t_connect_branch": 0.0,
            "t_queries":        0.0,
            "t_merge_branch":   0.0,
            "t_delete_branch":  0.0,
        }
        self.errors = 0
        self.merged = False
        self.per_query_durations: list = []

    @abstractmethod
    def create_branch(self) -> None: ...

    @abstractmethod
    def connect_branch(self) -> None: ...

    @abstractmethod
    def run_query(self, sql: str) -> None: ...

    @abstractmethod
    def merge_branch(self) -> None: ...

    @abstractmethod
    def delete_branch(self) -> None: ...

    @property
    def total_db_seconds(self) -> float:
        return sum(self.timings.values())


# ────────────────────────────────────────────────────────────────────────
# Doltgres: explicit physical branching via dolt_branch()
# ────────────────────────────────────────────────────────────────────────

class DoltgresTrialWorkspace(TrialWorkspace):
    """Per-trial physical branch on Doltgres.

    Lifecycle:
      create_branch:   open master_conn, SELECT dolt_branch('X', 'main')
      connect_branch:  open branch_conn at dbname='org_db/X'
      run_query:       execute on branch_conn
      merge_branch:    SELECT dolt_merge('X') on master_conn (which is on main)
      delete_branch:   SELECT dolt_branch('-d', 'X') on master_conn, close conns
    """

    def __init__(self, org_db: str, branch_name: str):
        super().__init__()
        self.org_db = org_db
        self.branch_name = branch_name
        self.master_conn: Optional[psycopg2.extensions.connection] = None
        self.branch_conn: Optional[psycopg2.extensions.connection] = None

    def _connect_master(self):
        return psycopg2.connect(
            host=os.environ.get("DOLTGRES_HOST", "localhost"),
            port=int(os.environ.get("DOLTGRES_PORT", "5433")),
            user=os.environ.get("DOLTGRES_USER", "postgres"),
            password=os.environ.get("DOLTGRES_PASSWORD", ""),
            dbname=self.org_db,
        )

    def create_branch(self):
        t0 = time.perf_counter()
        self.master_conn = self._connect_master()
        self.master_conn.autocommit = True
        with self.master_conn.cursor() as cur:
            cur.execute(
                f"SELECT dolt_branch('{self.branch_name}', 'main')"
            )
            cur.fetchall()
        self.timings["t_create_branch"] = time.perf_counter() - t0

    def connect_branch(self):
        t0 = time.perf_counter()
        self.branch_conn = psycopg2.connect(
            host=os.environ.get("DOLTGRES_HOST", "localhost"),
            port=int(os.environ.get("DOLTGRES_PORT", "5433")),
            user=os.environ.get("DOLTGRES_USER", "postgres"),
            password=os.environ.get("DOLTGRES_PASSWORD", ""),
            dbname=f"{self.org_db}/{self.branch_name}",
        )
        self.branch_conn.autocommit = True
        self.timings["t_connect_branch"] = time.perf_counter() - t0

    def run_query(self, sql: str):
        t0 = time.perf_counter()
        try:
            with self.branch_conn.cursor() as cur:
                cur.execute(sql)
                if cur.description:
                    cur.fetchall()
        except Exception:
            self.errors += 1
        dur = time.perf_counter() - t0
        self.timings["t_queries"] += dur
        self.per_query_durations.append(dur)

    def merge_branch(self):
        """Merge this trial's branch into main.

        Must close the branch_conn first - dolt_merge fails if the
        branch is in use by another session.
        """
        t0 = time.perf_counter()
        if self.branch_conn and not self.branch_conn.closed:
            self.branch_conn.close()
        try:
            with self.master_conn.cursor() as cur:
                cur.execute(
                    f"SELECT dolt_merge('{self.branch_name}')"
                )
                cur.fetchall()
            self.merged = True
        except Exception:
            self.errors += 1
        self.timings["t_merge_branch"] = time.perf_counter() - t0

    def delete_branch(self):
        t0 = time.perf_counter()
        if self.branch_conn and not self.branch_conn.closed:
            self.branch_conn.close()
        try:
            with self.master_conn.cursor() as cur:
                cur.execute(
                    f"SELECT dolt_branch('-d', '{self.branch_name}')"
                )
                cur.fetchall()
        except Exception:
            self.errors += 1
        if self.master_conn and not self.master_conn.closed:
            self.master_conn.close()
        self.timings["t_delete_branch"] = time.perf_counter() - t0


# ────────────────────────────────────────────────────────────────────────
# CockroachDB: implicit branching via SERIALIZABLE txn with deferred commit
# ────────────────────────────────────────────────────────────────────────

class CockroachTrialWorkspace(TrialWorkspace):
    """Per-trial logical branch on CockroachDB.

    Lifecycle:
      create_branch:   no-op at the DB level. MVCC doesn't need an explicit
                       branch-creation step; the branch is conceptually
                       'created' the moment the trial's first write happens
                       in its transaction.
      connect_branch:  open conn, SET ISOLATION LEVEL SERIALIZABLE,
                       turn off autocommit (open txn at first execute)
      run_query:       execute on conn (txn auto-started, MVCC isolation)
      merge_branch:    COMMIT (may raise 40001 if any other commit conflicted)
      delete_branch:   ROLLBACK if not merged, close conn

    Note: with this deferred-commit pattern AND only trial 0 committing
    per instance, COMMIT should never see a conflict because no other
    txn committed first. The 40001 catch is defensive.
    """

    def __init__(self, org_db: str):
        super().__init__()
        self.org_db = org_db
        self.conn: Optional[psycopg2.extensions.connection] = None

    def create_branch(self):
        # MVCC needs no explicit branch creation. t_create_branch stays 0.
        # We still record the timing call so the field exists; this is
        # itself a finding ("CockroachDB pays 0 for branch creation").
        self.timings["t_create_branch"] = 0.0

    def connect_branch(self):
        t0 = time.perf_counter()
        self.conn = psycopg2.connect(
            host=os.environ.get("COCKROACH_HOST", "localhost"),
            port=int(os.environ.get("COCKROACH_PORT", "26257")),
            user=os.environ.get("COCKROACH_USER", "root"),
            password=os.environ.get("COCKROACH_PASSWORD", ""),
            dbname=self.org_db,
        )
        # Set isolation BEFORE flipping autocommit off. With autocommit=True
        # this runs in its own implicit txn so the SET takes effect for the
        # session. Then we flip autocommit off so the first run_query opens
        # a long-lived SERIALIZABLE txn that we control commit/rollback on.
        self.conn.autocommit = True
        with self.conn.cursor() as cur:
            cur.execute(
                "SET SESSION CHARACTERISTICS AS TRANSACTION "
                "ISOLATION LEVEL SERIALIZABLE"
            )
        self.conn.autocommit = False
        self.timings["t_connect_branch"] = time.perf_counter() - t0

    def run_query(self, sql: str):
        t0 = time.perf_counter()
        try:
            with self.conn.cursor() as cur:
                cur.execute(sql)
                if cur.description:
                    cur.fetchall()
        except Exception:
            self.errors += 1
        dur = time.perf_counter() - t0
        self.timings["t_queries"] += dur
        self.per_query_durations.append(dur)

    def merge_branch(self):
        """COMMIT - persists this trial's writes to canonical state."""
        t0 = time.perf_counter()
        try:
            self.conn.commit()
            self.merged = True
        except psycopg2.errors.SerializationFailure:
            self.conn.rollback()
            self.merged = False
            self.errors += 1
        except Exception:
            self.conn.rollback()
            self.merged = False
            self.errors += 1
        self.timings["t_merge_branch"] = time.perf_counter() - t0

    def delete_branch(self):
        """ROLLBACK if not merged. Close conn."""
        t0 = time.perf_counter()
        if self.conn and not self.conn.closed:
            if not self.merged:
                try:
                    self.conn.rollback()
                except Exception:
                    pass
            self.conn.close()
        self.timings["t_delete_branch"] = time.perf_counter() - t0


# ────────────────────────────────────────────────────────────────────────
# TiDB: implicit branching via optimistic transaction (client-buffered writes)
# ────────────────────────────────────────────────────────────────────────

class TiDBTrialWorkspace(TrialWorkspace):
    """Per-trial logical branch on TiDB using optimistic transactions.

    Lifecycle:
      create_branch:   no-op (like Cockroach). The optimistic transaction's
                       client-side write buffer (membuffer) IS the branch.
      connect_branch:  open MySQL conn, BEGIN OPTIMISTIC. Writes buffer in
                       TiDB's membuffer with no execution-time locks, so N
                       concurrent trials writing the same row do NOT block
                       (verified by probe_tidb_occ.py). Conflict detection is
                       deferred to commit.
      run_query:       execute on the conn; RETURNING clauses are stripped for
                       MySQL via adapt_sql_for_tidb.
      merge_branch:    COMMIT (2PC prewrite checks conflicts; with only the
                       winner committing per instance, no conflict fires).
      delete_branch:   ROLLBACK if not merged (discards the membuffer), close.

    Unlike CockroachDB, the optimistic transaction can be held across the
    agent's reasoning - TiDB's GC window is ~10 min by default, vs FDB's hard
    5-second limit - so this fits the same hold-branch-across-reasoning model
    as the Doltgres and CockroachDB workspaces.
    """

    def __init__(self, org_db: str):
        super().__init__()
        if pymysql is None:
            raise RuntimeError("pymysql is required for the TiDB backend "
                               "(.venv/bin/pip install pymysql)")
        self.org_db = org_db
        self.conn = None

    def create_branch(self):
        # Optimistic txn needs no explicit branch creation; the membuffer is
        # the branch. t_create_branch stays 0 (itself a finding, like Cockroach).
        self.timings["t_create_branch"] = 0.0

    def connect_branch(self):
        t0 = time.perf_counter()
        self.conn = pymysql.connect(
            host=os.environ.get("TIDB_HOST", "127.0.0.1"),
            port=int(os.environ.get("TIDB_PORT", "4000")),
            user=os.environ.get("TIDB_USER", "root"),
            password=os.environ.get("TIDB_PASSWORD", ""),
            database=self.org_db,
            autocommit=True,   # explicit BEGIN OPTIMISTIC controls the txn
        )
        with self.conn.cursor() as cur:
            cur.execute("BEGIN OPTIMISTIC")
        self.timings["t_connect_branch"] = time.perf_counter() - t0

    def run_query(self, sql: str):
        t0 = time.perf_counter()
        try:
            with self.conn.cursor() as cur:
                cur.execute(adapt_sql_for_tidb(sql))
                if cur.description:
                    cur.fetchall()
        except Exception:
            self.errors += 1
        dur = time.perf_counter() - t0
        self.timings["t_queries"] += dur
        self.per_query_durations.append(dur)

    def merge_branch(self):
        """COMMIT - 2PC prewrite + commit; persists the winner's writes."""
        t0 = time.perf_counter()
        try:
            self.conn.commit()
            self.merged = True
        except Exception:
            # Optimistic commit can fail with a write conflict (error 9007);
            # for the winner-only-commit pattern this should not fire.
            try:
                self.conn.rollback()
            except Exception:
                pass
            self.merged = False
            self.errors += 1
        self.timings["t_merge_branch"] = time.perf_counter() - t0

    def delete_branch(self):
        """ROLLBACK if not merged (discards membuffer). Close conn."""
        t0 = time.perf_counter()
        if self.conn and self.conn.open:
            if not self.merged:
                try:
                    self.conn.rollback()
                except Exception:
                    pass
            self.conn.close()
        self.timings["t_delete_branch"] = time.perf_counter() - t0
