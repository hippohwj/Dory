"""
The TPC-C hybrid at fixed rates, after task 8's cross of five points
(tau-bench's stage hybrid-ol-cross): the agent's requests (tpcc_agents.py
--arrival-rate) and go-tpc's transactions (go-tpc-open --arrival-rate, see
go-tpc-open/) both sent at a fixed rate. This file runs each load alone
first, to find how fast each can be sent and still be served:

  python openai_agents/cross.py template [--database pg|2pl|occ]
      the template database: go-tpc's 20 warehouses, loaded once
  python openai_agents/cross.py oltp RATE [RATE ...] [--database pg|2pl|occ]
      go-tpc's transactions alone, RATE a second for --seconds (120) each,
      served by --threads (32) connections
  python openai_agents/cross.py agents METHOD RATE [RATE ...]
      the agent's requests alone, RATE a second (or N/min) for --seconds
      (300) each, skewness --skewness (1.5), each with --deadline (100)
      seconds from its arrival, on the mock model at 3 s a call
  python openai_agents/cross.py point AGENT_RATE OLTP_RATE [METHOD ...]
      a point of the cross: the agent's requests (AGENT_RATE a second, or
      N/min) and go-tpc's transactions (OLTP_RATE a second) together, for
      each method (the four on PostgreSQL by default); one line a method in
      OUT/cross.jsonl
  python openai_agents/cross.py summarize OUT
      summary.md from OUT's oltp.jsonl, agents.jsonl and cross.jsonl

The methods nocc, postgres, dory and dory-c2 run on PostgreSQL (--database
pg). Two lines run on SQL Server, both tpcc_agents.py's postgres method (the
whole request one SERIALIZABLE transaction) with go-tpc beside it, also
SERIALIZABLE, so that both loads run under the line's protocol: long-2pl on
disk-based tables (--database 2pl: two-phase locking; FOR UPDATE becomes an
update lock) and long-occ on memory-optimized tables (--database occ:
optimistic; both loads read each table through a view WITH (SERIALIZABLE),
see SqlServer). dory-2pl and dory-occ are dory-c2 on those two databases,
beside the same go-tpc. On PostgreSQL go-tpc is SERIALIZABLE too since
2026-12-23 (--isolation 6; until then READ COMMITTED, the default there),
and on every database it tries a transaction that lost a conflict again up
to 3 times (--retries 3) and gives it 1 s from its start, its tries included
(--txn-timeout, go-tpc-open's --txn-timeout): past it, it is rolled back and
counted as an error, a timeout. A line's "isolation" and "retry_limit" say
what its go-tpc ran with.

go-tpc loads CROSS_WAREHOUSES warehouses (20 by default) and the agent's
requests are drawn from them; another number gets databases of its own
(tpcc_cross_w3, tpcc_cross_tpl_w3_2pl, ...) and every line records it. At
one warehouse the agent supplies every item from its home warehouse, as
go-tpc's NewOrder does there (tpcc_agents.alternative_stock).

Before every run the run database (tpcc_cross; tpcc_cross_2pl,
tpcc_cross_occ) is made again from the template (tpcc_cross_tpl: a copy;
tpcc_cross_tpl_2pl, tpcc_cross_tpl_occ: a backup restored), with commits
that do not wait for the log's flush (synchronous_commit off,
DELAYED_DURABILITY = FORCED, on that database only), so every run starts
from the same data. PostgreSQL is reached as psql reaches it (PGHOST,
PGPORT, PGUSER, PGPASSWORD), SQL Server by the SQLAlchemy URL in
CROSS_MSSQL_URL (any database in it; the user needs to create databases and
restore backups). A run writes its logs into OUT (--out, by default
results/cross-<UTC time>) and one line into OUT/oltp.jsonl or
OUT/agents.jsonl; the CPU time the load's process used and the machine's
busy share are in the line, and the database server's when DB_CONTAINER
(PostgreSQL) or MSSQL_DB_CONTAINER (SQL Server) names its Docker
container.

A third SQL Server line, long-occ-cache, is Long-OCC + Cache: long-occ
with dory-c2's views and handles and the agent's model behind a cache of
whole requests (tpcc_agents.py's postgres-cache; its lines say "observing":
"c2" and count the cache's hits, a request). With --sampled-latency FILE (agents, point) the mock
answers at once and each model call is held to a latency drawn from FILE, a
calibration of a real model (tpcc_agents.py's TPCC_SAMPLED_LATENCY), with
the request's label and --seed: every line draws the same latencies for the
same arrival; --model-seconds is then not used, and the line records the
calibration.

From agent-tpcc/, with the environment of the agent's runs (TPCC's Python
in PY, go-tpc-open on PATH or in GO_TPC_OPEN).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import resource
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
# go-tpc's warehouses (CROSS_WAREHOUSES, 20 by default). Another number than 20 gets databases of its own
# (tpcc_cross_w3 and its template), so the 20 warehouses' stay as they are.
WAREHOUSES = int(os.environ.get("CROSS_WAREHOUSES", "20"))
OWN = "" if WAREHOUSES == 20 else f"_w{WAREHOUSES}"
# How many times a SQL Server run database's restore is tried (see SqlServer.reset).
RESTORE_TRIES = 3
TEMPLATE = os.environ.get("CROSS_TEMPLATE", "tpcc_cross_tpl" + OWN)
DATABASE = os.environ.get("CROSS_DATABASE", "tpcc_cross" + OWN)
METHODS = ("nocc", "postgres", "dory", "dory-c2")
# On SQL Server (SqlServer), 2pl its disk-based tables and occ its memory-optimized ones: the long transaction
# (tpcc_agents.py's postgres) as Long-2PL and Long-OCC, and dory-c2 as Dory (2PL) and Dory (OCC).
SQL_SERVER_LINES = ("long-2pl", "long-occ", "long-occ-cache", "dory-2pl", "dory-occ")
LINES = METHODS + SQL_SERVER_LINES
LINE_DATABASE = {"long-2pl": "2pl", "long-occ": "occ", "long-occ-cache": "occ", "dory-2pl": "2pl", "dory-occ": "occ"}
AGENT_METHOD = {"long-2pl": "postgres", "long-occ": "postgres", "long-occ-cache": "postgres-cache",
                "dory-2pl": "dory-c2", "dory-occ": "dory-c2"}

# A go-tpc line: "[Summary] NEW_ORDER - Takes(s): 120.0, Count: 1, ..., Max(ms): 3.1"
LINE = re.compile(r"\[(Current|Summary)\] (\S+)\s+- (.*)$")


# ============================================================
# The databases
# ============================================================

# The orders go-tpc's load writes in each district (o_id 1 to CUSTOMERS); the stock counters start at 0.
CUSTOMERS = 3000

# TPC-C's consistency conditions 2 to 4 (clause 3.3.2) and the stock counters, as agent-tpcc's repro/checks.py
# has them: an order ID taken twice or skipped, an order without all of its lines, a stock update lost or applied
# twice. Each query returns the rows that fail.
CONSISTENCY = (
    ("condition 2", """
        SELECT d_w_id, d_id, d_next_o_id, o.m, n.m FROM district
        LEFT JOIN (SELECT o_w_id, o_d_id, max(o_id) m FROM orders GROUP BY 1, 2) o
          ON o.o_w_id = d_w_id AND o.o_d_id = d_id
        LEFT JOIN (SELECT no_w_id, no_d_id, max(no_o_id) m FROM new_order GROUP BY 1, 2) n
          ON n.no_w_id = d_w_id AND n.no_d_id = d_id
        WHERE NOT (d_next_o_id - 1 = o.m AND o.m = n.m)"""),
    ("condition 3", """
        SELECT no_w_id, no_d_id, max(no_o_id) - min(no_o_id) + 1, count(*) FROM new_order
        GROUP BY 1, 2 HAVING max(no_o_id) - min(no_o_id) + 1 <> count(*)"""),
    ("condition 4", """
        SELECT o.w, o.d, o.n, l.n FROM (SELECT o_w_id w, o_d_id d, sum(o_ol_cnt) n FROM orders GROUP BY 1, 2) o
        LEFT JOIN (SELECT ol_w_id w, ol_d_id d, count(*) n FROM order_line GROUP BY 1, 2) l
          ON l.w = o.w AND l.d = o.d
        WHERE l.n IS DISTINCT FROM o.n"""),
    ("stock counters", f"""
        SELECT s.*, l.* FROM (SELECT sum(s_ytd) ytd, sum(s_order_cnt) orders, sum(s_remote_cnt) remote FROM stock) s,
        (SELECT coalesce(sum(ol_quantity), 0) ytd, count(*) orders,
                count(*) FILTER (WHERE ol_supply_w_id <> ol_w_id) remote
         FROM order_line WHERE ol_o_id > {CUSTOMERS}) l
        WHERE (s.ytd, s.orders, s.remote) <> (l.ytd, l.orders, l.remote)"""),
)

# The same in T-SQL.
CONSISTENCY_MSSQL = (
    ("condition 2", """
        SELECT d_w_id, d_id, d_next_o_id, o.m, n.m FROM district
        LEFT JOIN (SELECT o_w_id, o_d_id, max(o_id) m FROM orders GROUP BY o_w_id, o_d_id) o
          ON o.o_w_id = d_w_id AND o.o_d_id = d_id
        LEFT JOIN (SELECT no_w_id, no_d_id, max(no_o_id) m FROM new_order GROUP BY no_w_id, no_d_id) n
          ON n.no_w_id = d_w_id AND n.no_d_id = d_id
        WHERE NOT (d_next_o_id - 1 = o.m AND o.m = n.m)"""),
    ("condition 3", """
        SELECT no_w_id, no_d_id, max(no_o_id) - min(no_o_id) + 1, count(*) FROM new_order
        GROUP BY no_w_id, no_d_id HAVING max(no_o_id) - min(no_o_id) + 1 <> count(*)"""),
    ("condition 4", """
        SELECT o.w, o.d, o.n, l.n
        FROM (SELECT o_w_id w, o_d_id d, sum(o_ol_cnt) n FROM orders GROUP BY o_w_id, o_d_id) o
        LEFT JOIN (SELECT ol_w_id w, ol_d_id d, count(*) n FROM order_line GROUP BY ol_w_id, ol_d_id) l
          ON l.w = o.w AND l.d = o.d
        WHERE l.n IS DISTINCT FROM o.n"""),
    ("stock counters", f"""
        SELECT s.*, l.* FROM (SELECT sum(CAST(s_ytd AS bigint)) ytd, sum(CAST(s_order_cnt AS bigint)) orders,
                                     sum(CAST(s_remote_cnt AS bigint)) remote FROM stock) s,
        (SELECT coalesce(sum(CAST(ol_quantity AS bigint)), 0) ytd, count_big(*) orders,
                coalesce(sum(CASE WHEN ol_supply_w_id <> ol_w_id THEN 1 ELSE 0 END), 0) remote
         FROM order_line WHERE ol_o_id > {CUSTOMERS}) l
        WHERE s.ytd <> l.ytd OR s.orders <> l.orders OR s.remote <> l.remote"""),
)


def go_tpc_binary() -> str:
    return os.environ.get("GO_TPC_OPEN", "go-tpc-open")


class Postgres:
    """
    The four lines' database: PostgreSQL, reached as psql reaches it. The run
    database is made again from the template before every run, its commits
    not waiting for the log's flush (synchronous_commit off on it only).

    Its plans use the indexes (enable_seqscan off, since 2026-12-21): with
    few warehouses the planner reads the whole of district (10 rows a
    warehouse, a page or two) for one of its rows, and SSI then holds a
    read lock on the table, so that every NewOrder conflicts with every
    other, whatever their districts. PostgreSQL's documentation names this
    cost of a sequential scan under SERIALIZABLE and the remedy, index
    scans (13.2.3). Every method and go-tpc have the same setting.

    With it goes jit off: a table without an index is then still read
    sequentially, at a cost of 1e10, which makes the server compile the
    statement (about 0.1 s, for a table of two rows too). Dory clears such
    a table, its commit guard, in every db step; no other statement of the
    agent's or go-tpc's comes near the cost from which the server compiles.
    """

    kind = "pg"
    template, database = TEMPLATE, DATABASE
    container = os.environ.get("DB_CONTAINER")
    # go-tpc's isolation, sql.LevelSerializable (6), and its tries after a conflict, as on SQL Server
    # (until 2026-12-23 its own: READ COMMITTED, PostgreSQL's default, and none).
    isolation, retries = "SERIALIZABLE", 3
    run_options: tuple[str, ...] = ("--isolation", "6", "--retries", str(retries))

    @staticmethod
    def connect(database: str = "postgres"):
        import psycopg

        return psycopg.connect(dbname=database, autocommit=True)

    def reset(self) -> float:
        """The run database made again from the template; the seconds it took."""

        begin = time.perf_counter()
        with self.connect() as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{self.database}" WITH (FORCE)')
            conn.execute(f'CREATE DATABASE "{self.database}" TEMPLATE "{self.template}" STRATEGY FILE_COPY')
            conn.execute(f'ALTER DATABASE "{self.database}" SET synchronous_commit = off')
            # SSI (see the class text): no sequential scan where an index serves.
            conn.execute(f'ALTER DATABASE "{self.database}" SET enable_seqscan = off')
            conn.execute(f'ALTER DATABASE "{self.database}" SET jit = off')
        return time.perf_counter() - begin

    def consistency(self) -> dict[str, Any]:
        """The run database's consistency after a run: the problems found (none: it passed) and the seconds it took."""

        begin = time.perf_counter()
        problems = []
        with self.connect(self.database) as conn:
            for name, sql in CONSISTENCY:
                for row in conn.execute(sql).fetchall()[:5]:
                    problems.append(f"{name}: {list(row)}")
        return {"problems": problems, "seconds": round(time.perf_counter() - begin, 1)}

    def go_tpc(self, *args: str, database: str) -> list[str]:
        """go-tpc-open's command line; the password goes in GO_TPC_PASSWORD, not here."""

        return [go_tpc_binary(), *args, "-d", "postgres",
                "-H", os.environ.get("PGHOST", "127.0.0.1"), "-P", os.environ.get("PGPORT", "5432"),
                "-U", os.environ.get("PGUSER", os.environ.get("USER", "postgres")), "-D", database,
                "--conn-params", "sslmode=disable", "--warehouses", str(WAREHOUSES)]

    def go_tpc_env(self) -> dict[str, str]:
        env = dict(os.environ)
        if "PGPASSWORD" in env:
            env["GO_TPC_PASSWORD"] = env["PGPASSWORD"]
        return env

    def agent_url(self) -> str:
        return f"postgresql+psycopg:///{self.database}"

    def make_template(self, threads: int) -> None:
        """The template: an empty database, go-tpc's prepare (20 warehouses), VACUUM ANALYZE."""

        with self.connect() as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{self.template}" WITH (FORCE)')
            conn.execute(f'CREATE DATABASE "{self.template}"')
        subprocess.run(self.go_tpc("tpcc", "prepare", "-T", str(threads), database=self.template),
                       env=self.go_tpc_env(), check=True)
        with self.connect(self.template) as conn:
            # A parallel VACUUM needs more shared memory than a container's /dev/shm has by default (64 MB).
            conn.execute("SET max_parallel_maintenance_workers = 0")
            conn.execute("VACUUM ANALYZE")
            size = conn.execute("SELECT pg_size_pretty(pg_database_size(current_database()))").fetchone()[0]
        print(f"template {self.template}: {size}", flush=True)


class SqlServer:
    """
    The lines Long-2PL and Long-OCC: SQL Server at CROSS_MSSQL_URL (a
    mssql+pyodbc URL of a login that may create databases; its database part
    is not used). Both loads run SERIALIZABLE under the line's protocol: the
    agent's long transaction and go-tpc. Long-2PL's tables are disk-based,
    where SQL Server's SERIALIZABLE is two-phase locking (reads hold shared
    and key-range locks to the commit; go-tpc's FOR UPDATE an update lock).
    Long-OCC's are memory-optimized, where it is optimistic: such a table
    takes its level from a table hint, so each is behind a view that reads it
    WITH (SERIALIZABLE), which both loads use, the session at READ COMMITTED
    (go-tpc's --isolation 2; such tables refuse a higher session level). On
    both go-tpc runs a transaction the database gave up for a conflict (a
    deadlock victim, a write conflict, a failed validation) again, up to 3
    times. The template (<TEMPLATE>_2pl or _occ) is kept as a backup in the
    server's backup directory, restored as the run database (<DATABASE>_2pl or
    _occ) before every run; commits do not wait for the log's flush
    (DELAYED_DURABILITY FORCED, which the backup keeps). After the restore,
    on both: no parallel plans (MAXDOP 1, as usual for OLTP on SQL Server),
    every table's statistics updated (a memory-optimized table's come back
    empty) and later updates asynchronous, so that no query waits for
    statistics to be built in a run. Long-OCC's tables are in memory once the
    restored database is online; Long-2PL's are then read into the buffer
    pool, every index once, so that both start a run with their data in
    memory (a cold Long-2PL reads pages from the disk while it holds its
    locks).
    """

    container = os.environ.get("MSSQL_DB_CONTAINER")
    isolation, retries = "SERIALIZABLE", 3

    def __init__(self, memory: bool) -> None:
        self.memory = memory
        self.kind = "occ" if memory else "2pl"
        self.template, self.database = f"{TEMPLATE}_{self.kind}", f"{DATABASE}_{self.kind}"
        self.backup = f"{self.template}.bak"
        # go-tpc's isolation: sql.LevelSerializable (6) on disk-based tables; on memory-optimized ones
        # sql.LevelReadCommitted (2) for the session, the views giving SERIALIZABLE.
        self.run_options = ("--isolation", "2" if memory else "6", "--retries", str(self.retries))

    def url(self, database: str):
        from sqlalchemy import make_url

        if not os.environ.get("CROSS_MSSQL_URL"):
            raise SystemExit("CROSS_MSSQL_URL: the SQL Server's mssql+pyodbc URL")
        return make_url(os.environ["CROSS_MSSQL_URL"]).set(database=database)

    def engine(self, database: str = "master"):
        import sqlalchemy

        return sqlalchemy.create_engine(self.url(database), isolation_level="AUTOCOMMIT", poolclass=sqlalchemy.NullPool)

    @staticmethod
    def quote(name: str) -> str:
        return "[" + name.replace("]", "]]") + "]"

    @staticmethod
    def run_to_end(conn: Any, statement: str) -> None:
        """BACKUP and RESTORE report their progress as further results, which must all be read."""

        cursor = conn.connection.dbapi_connection.cursor()
        try:
            cursor.execute(statement)
            while cursor.nextset():
                pass
        finally:
            cursor.close()

    def drop(self, conn: Any, name: str) -> None:
        if conn.exec_driver_sql("SELECT DB_ID(?)", (name,)).scalar() is not None:
            state = conn.exec_driver_sql("SELECT state_desc FROM sys.databases WHERE name = ?", (name,)).scalar()
            if state == "OFFLINE":
                conn.exec_driver_sql(f"ALTER DATABASE {self.quote(name)} SET ONLINE")  # so DROP deletes its files
            conn.exec_driver_sql(f"ALTER DATABASE {self.quote(name)} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
            conn.exec_driver_sql(f"DROP DATABASE {self.quote(name)}")

    def reset(self) -> float:
        """The run database restored from the template's backup; the seconds it took."""

        begin = time.perf_counter()
        engine = self.engine()
        try:
            with engine.connect() as conn:
                files = conn.exec_driver_sql(f"RESTORE FILELISTONLY FROM DISK = N'{self.backup}'").mappings().all()
                data, log = conn.exec_driver_sql(
                    "SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS nvarchar(260)),"
                    " CAST(SERVERPROPERTY('InstanceDefaultLogPath') AS nvarchar(260))").one()
                moves = []
                for n, file in enumerate(files):
                    is_log = file["Type"] == "L"
                    suffix = ("_log" if is_log else "") + ("" if n < 2 else f"_{n}") + (".ldf" if is_log else ".mdf")
                    target = f"{log if is_log else data}{self.database}{suffix}"
                    moves.append(f"MOVE N'{file['LogicalName']}' TO N'{target}'")
                # Online: the last run's connections ended first. A restore cut short (a run stopped during its
                # reset) leaves the database RESTORING, which takes no ALTER, and the restore below replaces it.
                state = conn.exec_driver_sql("SELECT state_desc FROM sys.databases WHERE name = ?",
                                             (self.database,)).scalar()
                if state == "ONLINE":
                    conn.exec_driver_sql(
                        f"ALTER DATABASE {self.quote(self.database)} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
                restore = (f"RESTORE DATABASE {self.quote(self.database)} FROM DISK = N'{self.backup}'"
                           f" WITH REPLACE, " + ", ".join(moves))
                for attempt in range(1, RESTORE_TRIES + 1):
                    try:
                        self.run_to_end(conn, restore)
                        break
                    except Exception as e:
                        # A memory-optimized database's restore now and then fails in the engine's compilation
                        # of its tables (41316 after 41311, the database left unrecovered: 3414); the same
                        # restore again succeeds.
                        if attempt == RESTORE_TRIES or not any(n in str(e) for n in ("41316", "3414")):
                            raise
                        print(f"restore of {self.database} failed ({str(e)[:120]}); trying again", flush=True)
                        time.sleep(15)
                conn.exec_driver_sql(f"ALTER DATABASE {self.quote(self.database)} SET MULTI_USER")
        finally:
            engine.dispose()
        self.tune()
        if not self.memory:
            self.warm()
        return time.perf_counter() - begin

    def tune(self) -> None:
        """The run database at MAXDOP 1, its statistics updated, later updates asynchronous."""

        engine = self.engine(self.database)
        try:
            with engine.connect() as conn:
                conn.exec_driver_sql(f"ALTER DATABASE {self.quote(self.database)} SET AUTO_UPDATE_STATISTICS_ASYNC ON")
                conn.exec_driver_sql("ALTER DATABASE SCOPED CONFIGURATION SET MAXDOP = 1")
                tables = conn.exec_driver_sql("SELECT name FROM sys.tables WHERE is_ms_shipped = 0").all()
                for (table,) in tables:
                    conn.exec_driver_sql(f"UPDATE STATISTICS {self.quote(table)}")
        finally:
            engine.dispose()

    def warm(self) -> None:
        """The run database's disk-based tables read into the buffer pool: every index scanned once."""

        engine = self.engine(self.database)
        try:
            with engine.connect() as conn:
                indexes = conn.exec_driver_sql(
                    "SELECT OBJECT_NAME(object_id), name FROM sys.indexes"
                    " WHERE OBJECTPROPERTY(object_id, 'IsUserTable') = 1 AND index_id > 0").all()
                for table, index in indexes:
                    conn.exec_driver_sql(
                        f"SELECT COUNT_BIG(*) FROM {self.quote(table)} WITH (INDEX({self.quote(index)}))").scalar()
        finally:
            engine.dispose()

    def consistency(self) -> dict[str, Any]:
        begin = time.perf_counter()
        problems = []
        engine = self.engine(self.database)
        try:
            with engine.connect() as conn:
                for name, sql in CONSISTENCY_MSSQL:
                    for row in conn.exec_driver_sql(sql).fetchall()[:5]:
                        problems.append(f"{name}: {list(row)}")
        finally:
            engine.dispose()
        return {"problems": problems, "seconds": round(time.perf_counter() - begin, 1)}

    def go_tpc(self, *args: str, database: str) -> list[str]:
        url = self.url(database)
        return [go_tpc_binary(), *args, "-d", "mssql", "-H", url.host or "127.0.0.1", "-P", str(url.port or 1433),
                "-U", url.username or "", "-D", database, "--conn-params", "encrypt=disable", "--warehouses", str(WAREHOUSES)]

    def go_tpc_env(self) -> dict[str, str]:
        return {**os.environ, "GO_TPC_PASSWORD": self.url("master").password or ""}

    def agent_url(self) -> str:
        return self.url(self.database).render_as_string(hide_password=False)

    def make_template(self, threads: int) -> None:
        """
        The template: an empty database (with a filegroup for memory-optimized
        data on Long-OCC's), go-tpc's prepare (20 warehouses), statistics,
        delayed durability, then its backup. The template is then taken offline: the runs restore
        its backup, and online, memory-optimized, it would keep its rows in
        memory beside the run database's.
        """

        engine = self.engine()
        name = self.quote(self.template)
        try:
            with engine.connect() as conn:
                self.drop(conn, self.template)
                conn.exec_driver_sql(f"CREATE DATABASE {name}")
                conn.exec_driver_sql(f"ALTER DATABASE {name} SET RECOVERY SIMPLE")
                if self.memory:
                    directory = conn.exec_driver_sql(
                        "SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS nvarchar(260))").scalar()
                    conn.exec_driver_sql(
                        f"ALTER DATABASE {name} ADD FILEGROUP memory_optimized CONTAINS MEMORY_OPTIMIZED_DATA")
                    conn.exec_driver_sql(
                        f"ALTER DATABASE {name} ADD FILE (NAME = N'{self.template}_memory',"
                        f" FILENAME = N'{directory}{self.template}_memory') TO FILEGROUP memory_optimized")
            subprocess.run(self.go_tpc("tpcc", "prepare", "-T", str(threads), "--no-check",
                                       "--mssql-tables", "memory" if self.memory else "disk",
                                       database=self.template), env=self.go_tpc_env(), check=True)
            with engine.connect() as conn:
                conn.exec_driver_sql(f"USE {name}; EXEC sp_updatestats")
                conn.exec_driver_sql(f"ALTER DATABASE {name} SET DELAYED_DURABILITY = FORCED")
        finally:
            engine.dispose()
        self.back_up_template()

    def back_up_template(self) -> None:
        """A checkpoint, the template's backup, then the template offline."""

        engine = self.engine()
        name = self.quote(self.template)
        try:
            with engine.connect() as conn:
                conn.exec_driver_sql(f"USE {name}; CHECKPOINT")
                self.run_to_end(conn, f"BACKUP DATABASE {name} TO DISK = N'{self.backup}' WITH INIT, FORMAT,"
                                      " COMPRESSION")
                size = conn.exec_driver_sql(
                    f"SELECT SUM(CAST(size AS bigint)) * 8 / 1024 FROM sys.master_files"
                    f" WHERE database_id = DB_ID(?)", (self.template,)).scalar()
                conn.exec_driver_sql(f"ALTER DATABASE {name} SET OFFLINE WITH ROLLBACK IMMEDIATE")
        finally:
            engine.dispose()
        print(f"template {self.template}: {size} MB of files, backup {self.backup}", flush=True)


DATABASES = {"pg": Postgres, "2pl": lambda: SqlServer(memory=False), "occ": lambda: SqlServer(memory=True)}


def database_of(line: str):
    """The database a line runs on."""

    return DATABASES[LINE_DATABASE.get(line, "pg")]()


# The longest a go-tpc transaction may take from its start, its tries included, in seconds (0: no limit).
TXN_TIMEOUT = 1.0


def go_tpc_run(db: Any, rate: float, threads: int, seconds: int, txn_timeout: float = TXN_TIMEOUT) -> list[str]:
    """go-tpc-open's open loop on the run database, with the database's own options (SqlServer)."""

    timeout = ("--txn-timeout", f"{round(txn_timeout * 1000)}ms") if txn_timeout > 0 else ()
    return db.go_tpc("tpcc", "run", "-T", str(threads), "--arrival-rate", f"{rate:g}", "--time", f"{seconds}s",
                     "--interval", "1s", "--ignore-error", "--silence", *timeout, *db.run_options,
                     database=db.database)


def template(args: argparse.Namespace) -> None:
    DATABASES[args.database]().make_template(args.threads)


# ============================================================
# What a run used
# ============================================================

def machine_ticks() -> tuple[int, int]:
    """(busy, total) jiffies of the machine, from /proc/stat."""

    fields = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]]
    idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
    return sum(fields) - idle, sum(fields)


def container_usage(name: Optional[str]) -> Optional[float]:
    """CPU seconds the database's container has used, when one is named (DB_CONTAINER, MSSQL_DB_CONTAINER)."""

    if not name:
        return None
    try:
        cid = subprocess.run(["docker", "inspect", "--format", "{{.Id}}", name], capture_output=True,
                             text=True, check=True).stdout.strip()
        stat = Path(f"/sys/fs/cgroup/system.slice/docker-{cid}.scope/cpu.stat").read_text()
    except (OSError, subprocess.CalledProcessError):
        return None
    return int(re.search(r"usage_usec (\d+)", stat).group(1)) / 1e6


class Usage:
    """The CPU a run used: its child process's, the machine's busy share, the database's."""

    def __init__(self, container: Optional[str] = None) -> None:
        self.container = container

    def __enter__(self) -> "Usage":
        self.wall = time.perf_counter()
        self.children = resource.getrusage(resource.RUSAGE_CHILDREN)
        self.ticks = machine_ticks()
        self.db = container_usage(self.container)
        return self

    def __exit__(self, *exc: Any) -> None:
        wall = time.perf_counter() - self.wall
        children = resource.getrusage(resource.RUSAGE_CHILDREN)
        busy, total = machine_ticks()
        db = container_usage(self.container)
        cpu = (children.ru_utime - self.children.ru_utime) + (children.ru_stime - self.children.ru_stime)
        self.result = {
            "wall_s": round(wall, 1),
            "client_cores": round(cpu / wall, 2) if wall > 0 else None,
            "machine_busy": round((busy - self.ticks[0]) / max(1, total - self.ticks[1]), 3),
            "machine_cores": os.cpu_count(),
            "db_cores": round((db - self.db) / wall, 2) if db is not None and self.db is not None else None,
        }


# ============================================================
# go-tpc alone
# ============================================================

def parse_fields(text: str) -> dict[str, float]:
    """'Takes(s): 1.0, Count: 5, ...' as {'takes_s': 1.0, 'count': 5.0, ...}."""

    out = {}
    for part in text.split(", "):
        if ": " not in part:
            continue
        key, value = part.split(": ", 1)
        key = key.lower().replace("(s)", "_s").replace("(ms)", "_ms").replace(" ", "_").replace(".", "")
        try:
            out[key] = float(value)
        except ValueError:
            pass
    return out


def parse_gotpc(text: str) -> dict[str, Any]:
    """go-tpc-open's output: its summary per operation, tpmC and tpmTotal, the queue over the run."""

    summary: dict[str, dict[str, float]] = {}
    queue = []
    tpm: dict[str, float] = {}
    for raw in text.splitlines():
        m = LINE.search(raw)
        if m:
            kind, op, fields = m.group(1), m.group(2), parse_fields(m.group(3))
            if kind == "Summary":
                summary[op] = fields
            elif op == "OPEN_LOOP":
                queue.append(int(fields.get("queue", 0)))
            continue
        t = re.search(r"tpmC: ([\d.]+), tpmTotal: ([\d.]+)", raw)
        if t:
            tpm = {"tpmC": float(t.group(1)), "tpmTotal": float(t.group(2))}
    return {"summary": summary, "queue": queue, **tpm}


def oltp_line(rate: float, threads: int, seconds: int, parsed: dict[str, Any],
              txn_timeout: Optional[float] = None) -> dict[str, Any]:
    s = parsed["summary"]
    open_loop = s.get("OPEN_LOOP", {})
    response = s.get("RESPONSE", {})
    errors = int(s.get("RESPONSE_ERR", {}).get("count", 0))
    retries = int(s.get("RETRY", {}).get("count", 0))
    timeouts = int(s.get("TIMEOUT", {}).get("count", 0))
    arrived = int(open_loop.get("arrived", 0))
    done = int(open_loop.get("done", 0))
    queue = parsed["queue"]
    return {
        "rate": rate, "threads": threads, "seconds": seconds,
        "arrived": arrived, "done": done, "unfinished": int(open_loop.get("unfinished", 0)),
        "done_per_second": round(done / seconds, 1) if seconds else None,
        "committed_per_second": round((done - errors) / seconds, 1) if seconds else None,
        "done_share": round(done / arrived, 4) if arrived else None,
        "committed_share": round((done - errors) / arrived, 4) if arrived else None,
        "errors": errors,
        "retries": retries,
        "txn_timeout_s": txn_timeout,
        "timeouts": timeouts,
        "response_ms": {k: response.get(k) for k in ("avg_ms", "95th_ms", "99th_ms", "max_ms")},
        "queue_wait_ms": {k: s.get("QUEUE_WAIT", {}).get(k) for k in ("avg_ms", "95th_ms", "max_ms")},
        "queue_max": max(queue) if queue else None,
        "queue_last": queue[-1] if queue else None,
        "lag_max_ms": open_loop.get("lag_max_ms"),
        "tpmC": parsed.get("tpmC"), "tpmTotal": parsed.get("tpmTotal"),
        "kinds": {op: int(v.get("count", 0)) for op, v in s.items()
                  if op not in ("OPEN_LOOP", "QUEUE_WAIT", "RESPONSE", "RESPONSE_ERR", "RETRY", "TIMEOUT")},
    }


def oltp(args: argparse.Namespace) -> None:
    out = output(args)
    db = DATABASES[args.database]()
    for rate in args.rates:
        name = f"oltp-o{rate:g}" if db.kind == "pg" else f"oltp-{db.kind}-o{rate:g}"
        if already_run(out, "oltp.jsonl", name, args):
            continue
        reset_s = db.reset()
        log = out / f"{name}.gotpc.log"
        command = go_tpc_run(db, rate, args.threads, args.seconds, args.txn_timeout)
        print(f"[{stamp()}] {name}: {args.seconds} s, {args.threads} threads (reset {reset_s:.0f} s)", flush=True)
        with Usage(db.container) as usage, log.open("w") as f:
            subprocess.run(command, env=db.go_tpc_env(), stdout=f, stderr=subprocess.STDOUT, check=False)
        line = {"run": name, "database": db.kind, "warehouses": WAREHOUSES,
                **oltp_line(rate, args.threads, args.seconds, parse_gotpc(log.read_text()), args.txn_timeout),
                "isolation": db.isolation, "retry_limit": db.retries,
                "usage": usage.result, "reset_s": round(reset_s, 1)}
        append(out / "oltp.jsonl", line)
        print(f"[{stamp()}] {name}: arrived {line['arrived']}, done {line['done']} ({line['done_per_second']}/s), "
              f"errors {line['errors']} (timeouts {line['timeouts']}), unfinished {line['unfinished']}, response avg/p95 {line['response_ms']['avg_ms']}/"
              f"{line['response_ms']['95th_ms']} ms, client {usage.result['client_cores']} cores, "
              f"machine {usage.result['machine_busy']:.0%}", flush=True)


# ============================================================
# The agent alone
# ============================================================

def quantile(values: list[float], q: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(round(q * len(ordered))) - 1))]


def p95(values: list[float]) -> Optional[float]:
    return quantile(values, 0.95)


def agent_line(summary: dict[str, Any], records: list[dict[str, Any]],
               deadline: Optional[float] = None) -> dict[str, Any]:
    """A run of the agent, measured as task 8's cross measures its requests (the window: the arrivals' time)."""

    stats = summary["open_loop"]
    window = stats["measurement_duration_s"]
    deadline = summary.get("deadline_seconds") or deadline
    ended = [r for r in records if r["finished_s"] <= window]
    succeeded = [r for r in ended if r["status"] == "SUCCESS"]
    latencies = [r["end_to_end_latency_s"] for r in records]
    # As task 8's cross: a request that timed out counts as its deadline (Dory checks it between steps only).
    capped = [min(x, deadline) if deadline and r.get("timed_out") else x for x, r in zip(latencies, records)]
    calls_ended = sum(r["model_calls"] for r in ended)
    tools_ended = sum(sum(r.get("tool_calls", {}).values()) for r in ended)
    aborts_ended = sum(aborts(r) for r in ended)
    # From 60 s on: the first requests' time (about 15 s) only fills the pipeline.
    in_progress = [(t, sum(1 for r in records if r["scheduled_s"] <= t < r["finished_s"]))
                   for t in range(60, int(window) + 1, 5)]
    transactions = stats.get("transactions_in_window")
    return {
        "rate": stats["arrival_rate_target"], "seconds": window,
        "offered_per_min": round(stats["arrival_rate_target"] * 60, 2),
        "planned": stats["planned_arrivals"], "submitted": stats["submitted_arrivals"],
        "missed": stats["missed_arrivals"],
        "dispatch_lag_max_s": (stats.get("dispatch_lag_seconds") or {}).get("max"),
        "completed_per_min": round(len(ended) / window * 60, 2),
        "succeeded_per_min": round(len(succeeded) / window * 60, 2),
        "succeeded": sum(r["status"] == "SUCCESS" for r in records),
        "failed": sum(r["status"] != "SUCCESS" for r in records),
        "timed_out": sum(bool(r.get("timed_out")) for r in records),
        "success_share": round(sum(r["status"] == "SUCCESS" for r in records) / len(records), 4) if records else None,
        "latency_s": {"avg": round(sum(latencies) / len(latencies), 2) if latencies else None,
                      "p95": round(p95(latencies), 2) if latencies else None},
        "latency_capped_s": {"avg": round(sum(capped) / len(capped), 2) if capped else None,
                             "p95": round(p95(capped), 2) if capped else None,
                             "p99": round(quantile(capped, 0.99), 2) if capped else None},
        "success_latency_s": {"avg": round(sum(r["end_to_end_latency_s"] for r in succeeded) / len(succeeded), 2)
                              if succeeded else None,
                              "p95": round(p95([r["end_to_end_latency_s"] for r in succeeded]), 2)
                              if succeeded else None},
        "model_calls_per_success": round(calls_ended / len(succeeded), 2) if succeeded else None,
        # A sampled run's calls priced at the calibrated model's mean tokens a class (tpcc_agents' model_cost).
        "model_cost_per_success": {
            k: round(sum(r["model_cost"][k] for r in ended if "model_cost" in r) / len(succeeded), 6)
            for k in ("prompt_tokens", "cached_tokens", "completion_tokens", "dollars")
        } if succeeded and any("model_cost" in r for r in ended) else None,
        "tool_calls_per_success": round(tools_ended / len(succeeded), 2) if succeeded else None,
        "aborts_per_success": round(aborts_ended / len(succeeded), 2) if succeeded else None,
        "backlog_growth": growth(in_progress, stats["arrival_rate_target"]),
        "transactions": transactions,
        "transactions_per_success": round(transactions["count"] / len(succeeded), 2)
        if transactions and succeeded else None,
        "model_calls_per_request": summary.get("model_calls_per_request"),
        # Long-OCC + Cache: how its model reads the tools' results, and the calls its cache answered.
        **({"observing": summary.get("observing"),
            "cache_hits_per_request": round(summary["cache_hits"] / len(records), 2) if records else None}
           if "cache_hits" in summary else {}),
        "peak_active": stats.get("peak_active_in_window"),
        "drain_s": round(stats.get("drain_seconds", 0), 1),
        "dory": summary.get("dory"),
        "errors": summary.get("dory_errors") or summary.get("attempt_errors"),
    }


def agent_env(args: argparse.Namespace, db: Any) -> dict[str, str]:
    env = dict(os.environ)
    # His mock refuses fewer than 3 warehouses; it uses the number only to name the next two warehouses it asks
    # about, which below 3 the tool answers for the warehouses that exist (at one, the home one).
    env.update({"MOCK_LLM": "1", "MOCK_LLM_DELAY": f"{args.model_seconds:g}",
                "MOCK_WAREHOUSES": str(max(WAREHOUSES, 3)), "TPCC_WAREHOUSES": str(WAREHOUSES),
                "OPENAI_MODEL": "mock-tpcc", "TPCC_DATABASE_URL": db.agent_url()})
    env.pop("TPCC_EARLY_VALIDATION", None)
    env.pop("TPCC_SAMPLED_LATENCY", None)
    env.pop("TPCC_RETRY_TO_DEADLINE", None)
    if args.retry_to_deadline:
        env["TPCC_RETRY_TO_DEADLINE"] = "1"
    env.pop("TPCC_TASK8_RETRIES", None)
    if getattr(args, "task8_retries", False):
        env["TPCC_TASK8_RETRIES"] = "1"
    if getattr(args, "early_validation", None):
        env["TPCC_EARLY_VALIDATION"] = args.early_validation
    # A long transaction keeps its connection for the whole request: a pool for every request in flight (each
    # client's of its own, when there are several).
    inflight = math.ceil(args.max_inflight / getattr(args, "clients", 1))
    if inflight > 128 and "TPCC_POOL_SIZE" not in env:
        env["TPCC_POOL_SIZE"] = str(inflight)
    if getattr(args, "sampled_latency", None):
        env.update({"TPCC_SAMPLED_LATENCY": str(Path(args.sampled_latency).resolve()), "MOCK_LLM_DELAY": "0"})
    return env


def model_part(args: argparse.Namespace) -> dict[str, Any]:
    """What a line records of the model: the mock's time a call, or the calibration its calls drew from."""

    if getattr(args, "sampled_latency", None):
        path = Path(args.sampled_latency).resolve()
        return {"model_seconds": None, "sampled_latency": {
            "path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}}
    return {"model_seconds": args.model_seconds}


def agent_command(args: argparse.Namespace, method: str, rate: float, out: Path, name: str) -> list[str]:
    # The rate in full: 1/30 a second as 0.0333333 would plan 9 requests in 300 s, not 10.
    return [os.environ.get("PY", sys.executable), "-u", str(HERE / "tpcc_agents.py"),
            "--method", AGENT_METHOD.get(method, method),
            "--arrival-rate", f"{rate:.12g}", "--duration", str(args.seconds),
            "--max-inflight", str(args.max_inflight), "--skewness", f"{args.skewness:g}",
            "--seed", str(args.seed), "--deadline", f"{args.deadline:g}",
            *(["--clients", str(args.clients)] if getattr(args, "clients", 1) > 1 else []),
            "--out", str(out / f"{name}.summary.json"), "--records", str(out / f"{name}.records.jsonl"),
            "--transactions", str(out / f"{name}.transactions.csv")]


def aborts(record: dict[str, Any]) -> int:
    """What a request lost to conflicts: the baselines' failed attempts, Dory's failed validates (conflicts, deviations)."""

    if "dory" in record:
        return record["dory"].get("conflicts", 0) + record["dory"].get("deviations", 0)
    return len(record.get("attempt_history", []))


def growth(samples: list[tuple[float, float]], rate: float) -> Optional[float]:
    """The least-squares slope of a backlog over time, as a share of the arrival rate (task 8's backlog growth)."""

    if len(samples) < 3 or not rate:
        return None
    n = len(samples)
    mx = sum(x for x, _ in samples) / n
    my = sum(y for _, y in samples) / n
    sxx = sum((x - mx) ** 2 for x, _ in samples)
    slope = sum((x - mx) * (y - my) for x, y in samples) / sxx if sxx else 0.0
    return round(slope / rate, 4)


def agents(args: argparse.Namespace) -> None:
    out = output(args)
    db = database_of(args.method)
    env = agent_env(args, db)
    for rate in args.rates:
        name = f"agents-{args.method}-a{rate:g}"
        if getattr(args, "early_validation", None):
            name += f"-early-{args.early_validation}"
        if already_run(out, "agents.jsonl", name, args):
            continue
        reset_s = db.reset()
        command = agent_command(args, args.method, rate, out, name)
        print(f"[{stamp()}] {name}: {args.seconds} s, skewness {args.skewness:g}, deadline {args.deadline:g} s "
              f"(reset {reset_s:.0f} s)", flush=True)
        with Usage(db.container) as usage, (out / f"{name}.agent.log").open("w") as f:
            done = subprocess.run(command, env=env, stdout=f, stderr=subprocess.STDOUT, check=False)
        if done.returncode != 0:
            print(f"[{stamp()}] {name}: exit {done.returncode}, see {name}.agent.log", flush=True)
            continue
        summary = json.loads((out / f"{name}.summary.json").read_text())
        records = [json.loads(x) for x in (out / f"{name}.records.jsonl").read_text().splitlines() if x]
        line = {"run": name, "method": args.method, "database": db.kind, "warehouses": WAREHOUSES,
                "skewness": args.skewness,
                "deadline_s": args.deadline, "seed": args.seed, "max_inflight": args.max_inflight,
                "retry_to_deadline": args.retry_to_deadline, "task8_retries": args.task8_retries,
                "clients": args.clients,
                "client_cores_each": summary["open_loop"].get("clients", {}).get("cores"),
                **({"early_validation": summary["early_validation"]} if getattr(args, "early_validation", None) else {}),
                **model_part(args), **agent_line(summary, records, args.deadline),
                "usage": usage.result, "reset_s": round(reset_s, 1)}
        append(out / "agents.jsonl", line)
        print(f"[{stamp()}] {name}: submitted {line['submitted']}/{line['planned']}, succeeded {line['succeeded']}, "
              f"timed out {line['timed_out']}, completed {line['completed_per_min']}/min of "
              f"{line['offered_per_min']}, latency avg/p95 {line['latency_s']['avg']}/{line['latency_s']['p95']} s, "
              f"client {usage.result['client_cores']} cores, machine {usage.result['machine_busy']:.0%}", flush=True)
        if args.stop_when_behind and behind(line):
            print(f"[{stamp()}] {args.method} is behind at {rate:g} a second: no higher rate", flush=True)
            break


def behind(line: dict[str, Any]) -> bool:
    """The agent did not keep up: under 90% of its requests placed, or the client missed 1% of the arrivals."""

    return (line["success_share"] or 0) < 0.9 or line["missed"] > 0.01 * line["planned"]


# ============================================================
# A point of the cross: both loads together
# ============================================================

class Child:
    """A process whose output is read line by line, each line written to a log with the time it came."""

    def __init__(self, command: list[str], env: dict[str, str], log: Path, marker: Optional[str] = None) -> None:
        self.log = log.open("w")
        self.marker = marker
        self.seen = threading.Event()
        self.marker_epoch: Optional[float] = None
        self.process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.started_epoch = time.time()
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self) -> None:
        for line in self.process.stdout:
            now = time.time()
            self.log.write(f"{now:.3f} {line}")
            if self.marker and not self.seen.is_set() and self.marker in line:
                self.marker_epoch = now
                self.seen.set()
        self.log.flush()

    def wait(self) -> tuple[int, float]:
        """Its exit status and the CPU seconds it used."""

        _, status, usage = os.wait4(self.process.pid, 0)
        self.process.returncode = os.waitstatus_to_exitcode(status)
        self.reader.join()
        self.log.close()
        return self.process.returncode, usage.ru_utime + usage.ru_stime

    def kill(self) -> None:
        if self.process.poll() is None:
            self.process.kill()


def stamped(text: str) -> list[tuple[float, str, dict[str, float]]]:
    """go-tpc's stamped [Current] lines: (epoch, operation, fields)."""

    out = []
    for raw in text.splitlines():
        stamp_, _, rest = raw.partition(" ")
        m = LINE.search(rest)
        if m and m.group(1) == "Current":
            try:
                out.append((float(stamp_), m.group(2), parse_fields(m.group(3))))
            except ValueError:
                pass
    return out


def timeline(begin: float, seconds: int, current: list[tuple[float, str, dict[str, float]]],
             records: list[dict[str, Any]], step: int = 5) -> list[dict[str, Any]]:
    """5 s steps from the agent's start: go-tpc's done, arrived and queue; the requests arrived, ended, placed, in progress."""

    rows = []
    end = max([seconds] + [int(r["finished_s"]) + 1 for r in records])
    for lo in range(0, end, step):
        hi = lo + step
        inside = [(op, f) for at, op, f in current if lo < at - begin <= hi]
        queue = [f.get("queue", 0) for op, f in inside if op == "OPEN_LOOP"]
        rows.append({
            "t_s": hi,
            "oltp_done": int(sum(f.get("count", 0) for op, f in inside if op in ("RESPONSE", "RESPONSE_ERR"))),
            "oltp_arrived": int(sum(f.get("arrived", 0) for op, f in inside if op == "OPEN_LOOP")),
            "oltp_queue": int(queue[-1]) if queue else None,
            "agent_arrived": sum(1 for r in records if lo <= r["scheduled_s"] < hi),
            "agent_ended": sum(1 for r in records if lo <= r["finished_s"] < hi),
            "agent_placed": sum(1 for r in records if lo <= r["finished_s"] < hi and r["status"] == "SUCCESS"),
            "agent_in_progress": sum(1 for r in records if r["scheduled_s"] <= hi < r["finished_s"]),
        })
    return rows


def point(args: argparse.Namespace) -> None:
    out = output(args)
    for method in args.methods:
        db = database_of(method)
        env = agent_env(args, db)
        name = f"cross-{method}-a{args.agent_rate:g}-o{args.oltp_rate:g}"
        if already_run(out, "cross.jsonl", name, args):
            continue
        reset_s = db.reset()
        print(f"[{stamp()}] {name}: {args.seconds} s, agent {args.agent_rate * 60:g}/min, OLTP {args.oltp_rate:g}/s "
              f"(reset {reset_s:.0f} s)", flush=True)
        with Usage(db.container) as usage:
            agent = Child(agent_command(args, method, args.agent_rate, out, name), env, out / f"{name}.agent.log",
                          marker="[MEASUREMENT START]")
            if not agent.seen.wait(300):
                agent.kill()
                agent.wait()
                print(f"[{stamp()}] {name}: the agent did not start, see {name}.agent.log", flush=True)
                continue
            go = Child(go_tpc_run(db, args.oltp_rate, args.threads, args.seconds, args.txn_timeout), db.go_tpc_env(),
                       out / f"{name}.gotpc.log")
            go_status, go_cpu = go.wait()
            agent_status, agent_cpu = agent.wait()
        if agent_status != 0:
            print(f"[{stamp()}] {name}: agent exit {agent_status}, see {name}.agent.log", flush=True)
            continue
        checked = db.consistency()
        summary = json.loads((out / f"{name}.summary.json").read_text())
        records = [json.loads(x) for x in (out / f"{name}.records.jsonl").read_text().splitlines() if x]
        text = (out / f"{name}.gotpc.log").read_text()
        begin = summary["open_loop"]["measurement_start_epoch"]
        current = stamped(text)
        queue = [(at - go.started_epoch, f.get("queue", 0)) for at, op, f in current if op == "OPEN_LOOP"]
        oltp_part = oltp_line(args.oltp_rate, args.threads, args.seconds, parse_gotpc(text), args.txn_timeout)
        oltp_part["backlog_growth"] = growth(queue, args.oltp_rate)
        oltp_part.update(isolation=db.isolation, retry_limit=db.retries)
        rows = timeline(begin, args.seconds, current, records)
        with (out / f"{name}.timeline.csv").open("w") as f:
            f.write(",".join(rows[0]) + "\n")
            for row in rows:
                f.write(",".join("" if v is None else str(v) for v in row.values()) + "\n")
        line = {"run": name, "method": method, "database": db.kind, "warehouses": WAREHOUSES,
                "agent_rate": args.agent_rate,
                "oltp_rate": args.oltp_rate,
                "skewness": args.skewness, "deadline_s": args.deadline, "seed": args.seed,
                "max_inflight": args.max_inflight, "retry_to_deadline": args.retry_to_deadline,
                "task8_retries": args.task8_retries, **model_part(args),
                "seconds": args.seconds, "oltp_start_offset_s": round(go.started_epoch - begin, 3),
                "go_tpc_exit": go_status, "agent": agent_line(summary, records, args.deadline), "oltp": oltp_part,
                "usage": {**usage.result, "agent_cores": round(agent_cpu / usage.result["wall_s"], 2),
                          "go_tpc_cores": round(go_cpu / usage.result["wall_s"], 2)},
                "consistency": checked, "reset_s": round(reset_s, 1)}
        append(out / "cross.jsonl", line)
        a, o = line["agent"], line["oltp"]
        print(f"[{stamp()}] {name}: agent placed {a['succeeded']}/{a['submitted']} ({a['succeeded_per_min']}/min), "
              f"timed out {a['timed_out']}, latency avg/p95 {a['latency_capped_s']['avg']}/{a['latency_capped_s']['p95']} s; "
              f"OLTP done {o['done_per_second']}/s of {args.oltp_rate:g}, errors {o['errors']} "
              f"(timeouts {o['timeouts']}), unfinished {o['unfinished']}, "
              f"response avg/p95 {o['response_ms']['avg_ms']}/{o['response_ms']['95th_ms']} ms; "
              f"offset {line['oltp_start_offset_s']} s; consistency "
              f"{'ok' if not checked['problems'] else checked['problems']} ({checked['seconds']} s)", flush=True)


# ============================================================
# The summary
# ============================================================

def read_lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text().splitlines() if x] if path.exists() else []


def summary_md(out: Path) -> str:
    rows = ["# Each load alone", ""]
    oltp_rows = read_lines(out / "oltp.jsonl")
    if oltp_rows:
        rows += ["## go-tpc's transactions alone", "",
                 "| database | rate /s | threads | done /s | done share | errors (timeouts) | unfinished | retries |"
                 " response avg / P95 ms | queue max | client cores | DB cores | machine busy |",
                 "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|"]
        for r in sorted(oltp_rows, key=lambda r: (r.get("database", "pg"), r["threads"], r["rate"])):
            u = r["usage"]
            rows.append(f"| {r.get('database', 'pg')} | {r['rate']:g} | {r['threads']} | {r['done_per_second']} | "
                        f"{r['done_share']:.2%} | {r.get('errors', 0)} ({r.get('timeouts', 0)}) | "
                        f"{r['unfinished']} | {r.get('retries', 0)} | "
                        f"{r['response_ms']['avg_ms']} / {r['response_ms']['95th_ms']} | "
                        f"{r['queue_max']} | {u['client_cores']} | {u['db_cores']} | {u['machine_busy']:.0%} |")
        rows.append("")
    agent_rows = read_lines(out / "agents.jsonl")
    if agent_rows:
        rows += ["## The agent's requests alone", "",
                 "| method | offered /min | completed /min | succeeded | timed out | latency avg / P95 s |"
                 " model calls a success | submitted | client cores | machine busy |",
                 "|---|---:|---:|---:|---:|---|---:|---:|---:|---:|"]
        order = {m: i for i, m in enumerate(LINES)}
        for r in sorted(agent_rows, key=lambda r: (order.get(r["method"], 9), r["rate"])):
            u = r["usage"]
            rows.append(f"| {r['method']} | {r['rate'] * 60:g} | {r['completed_per_min']} | "
                        f"{r['succeeded']} of {r['submitted']} | {r['timed_out']} | {r['latency_s']['avg']} / "
                        f"{r['latency_s']['p95']} | {r['model_calls_per_success']} | {r['submitted']} of "
                        f"{r['planned']} | {u['client_cores']} | {u['machine_busy']:.0%} |")
        rows.append("")
    cross_rows = read_lines(out / "cross.jsonl")
    if cross_rows:
        rows += ["## The cross: both loads together", "",
                 "| method | agent /min | OLTP /s | placed /min | placed | timed out | latency avg / P95 s |"
                 " model calls a success | aborts a success | OLTP done /s | OLTP errors (timeouts) |"
                 " OLTP unfinished | OLTP response avg / P95 ms | agent cores | DB cores |",
                 "|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|---:|---:|"]
        order = {m: i for i, m in enumerate(LINES)}
        for r in sorted(cross_rows, key=lambda r: (r["agent_rate"], r["oltp_rate"], order.get(r["method"], 9))):
            a, o, u = r["agent"], r["oltp"], r["usage"]
            rows.append(f"| {r['method']} | {r['agent_rate'] * 60:g} | {r['oltp_rate']:g} | {a['succeeded_per_min']} | "
                        f"{a['succeeded']} of {a['submitted']} | {a['timed_out']} | {a['latency_capped_s']['avg']} / "
                        f"{a['latency_capped_s']['p95']} | {a['model_calls_per_success']} | "
                        f"{a['aborts_per_success']} | {o['done_per_second']} | {o.get('errors', 0)} "
                        f"({o.get('timeouts', 0)}) | {o['unfinished']} | "
                        f"{o['response_ms']['avg_ms']} / {o['response_ms']['95th_ms']} | {u['agent_cores']} | "
                        f"{u['db_cores']} |")
        rows.append("")
    return "\n".join(rows)


def summarize(args: argparse.Namespace) -> None:
    out = Path(args.out_dir)
    text = summary_md(out)
    (out / "summary.md").write_text(text + "\n")
    print(text)


# ============================================================

def stamp() -> str:
    return time.strftime("%H:%M:%S", time.gmtime())


def append(path: Path, line: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def already_run(out: Path, lines: str, name: str, args: argparse.Namespace) -> bool:
    """With --skip-done: the run is in the directory's lines already (a chain started again goes on from there)."""

    path = out / lines
    if not getattr(args, "skip_done", False) or not path.exists():
        return False
    if any(json.loads(x).get("run") == name for x in path.read_text().splitlines() if x.strip()):
        print(f"[{stamp()}] {name}: in {lines} already, skipped", flush=True)
        return True
    return False


def output(args: argparse.Namespace) -> Path:
    out = Path(args.out or HERE / "results" / time.strftime("cross-%Y%m%dT%H%M%SZ", time.gmtime()))
    out.mkdir(parents=True, exist_ok=True)
    config = {k: v for k, v in vars(args).items() if k not in ("func", "out")}
    if config.get("sampled_latency") and "model_seconds" in config:
        config["model_seconds"] = None  # the calls take the calibration's latencies, not the mock's (model_part)
    append(out / "config.jsonl", {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                  "warehouses": WAREHOUSES, **config})
    print(f"output {out}", flush=True)
    return out


def agent_rate(text: str) -> float:
    """Requests a second, or a minute as N/min (4/min is 1/15 a second, in full)."""

    return float(text[:-4]) / 60 if text.endswith("/min") else float(text)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(required=True)

    p = commands.add_parser("template", help="load the template database")
    p.add_argument("--threads", type=int, default=8, help="go-tpc's threads for the load")
    p.add_argument("--database", choices=tuple(DATABASES), default="pg",
                   help="PostgreSQL, or SQL Server's disk-based (2pl) or memory-optimized (occ) tables")
    p.set_defaults(func=template)

    p = commands.add_parser("oltp", help="go-tpc's transactions alone at fixed rates")
    p.add_argument("--skip-done", action="store_true",
                   help="leave out the runs the output directory's lines have already")
    p.add_argument("rates", type=float, nargs="+", help="transactions a second")
    p.add_argument("--database", choices=tuple(DATABASES), default="pg",
                   help="PostgreSQL, or SQL Server's disk-based (2pl) or memory-optimized (occ) tables")
    p.add_argument("--threads", type=int, default=32, help="go-tpc-open's connections (-T)")
    p.add_argument("--seconds", type=int, default=120, help="a rate's time")
    p.add_argument("--txn-timeout", type=float, default=TXN_TIMEOUT,
                   help="seconds a go-tpc transaction may take from its start, its tries included (0: no limit)")
    p.add_argument("--out", default=None)
    p.set_defaults(func=oltp)

    p = commands.add_parser("agents", help="the agent's requests alone at fixed rates")
    p.add_argument("--skip-done", action="store_true",
                   help="leave out the runs the output directory's lines have already")
    p.add_argument("method", choices=LINES)
    p.add_argument("rates", type=agent_rate, nargs="+", help="requests a second, or N/min")
    p.add_argument("--seconds", type=int, default=300, help="a rate's arrivals")
    p.add_argument("--skewness", type=float, default=1.5)
    p.add_argument("--deadline", type=float, default=100.0, help="seconds a request has from its arrival")
    p.add_argument("--model-seconds", type=float, default=3.0, help="the mock model's time a call")
    p.add_argument("--sampled-latency", default=None, metavar="FILE",
                   help="each model call held to a latency drawn from this calibration (module text)")
    p.add_argument("--max-inflight", type=int, default=128, help="requests run at once; the others wait their turn")
    p.add_argument("--clients", type=int, default=1,
                   help="the client processes the requests are spread over, --max-inflight divided between them")
    p.add_argument("--retry-to-deadline", action="store_true",
                   help="a request is tried until its deadline under every method, as task 8's are, not up to 3 "
                        "retries (tpcc_agents.py's TPCC_RETRY_TO_DEADLINE)")
    p.add_argument("--task8-retries", action="store_true",
                   help="a long transaction waits before a retry as task 8's do (1 ms, 1.5 times longer each time, up "
                        "to 2 s), and only the deadline cuts an attempt (tpcc_agents.py's TPCC_TASK8_RETRIES)")
    p.add_argument("--early-validation", choices=("off", "repair"), default=None,
                   help="Dory's setting of that name, for dory and dory-c2 (by default the open loop's, repair)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--stop-when-behind", action="store_true",
                   help="no higher rate once a rate is behind (under 90%% placed, or 1%% of arrivals missed)")
    p.add_argument("--out", default=None)
    p.set_defaults(func=agents)

    p = commands.add_parser("point", help="a point of the cross: both loads together, for each method")
    p.add_argument("--skip-done", action="store_true",
                   help="leave out the runs the output directory's lines have already")
    p.add_argument("agent_rate", type=agent_rate, help="the agent's requests a second, or N/min")
    p.add_argument("oltp_rate", type=float, help="go-tpc's transactions a second")
    p.add_argument("methods", nargs="*", default=list(METHODS), metavar="METHOD",
                   help=f"of {', '.join(LINES)} (by default {', '.join(METHODS)})")
    p.add_argument("--seconds", type=int, default=300, help="both loads' arrivals")
    p.add_argument("--threads", type=int, default=32, help="go-tpc-open's connections (-T)")
    p.add_argument("--txn-timeout", type=float, default=TXN_TIMEOUT,
                   help="seconds a go-tpc transaction may take from its start, its tries included (0: no limit)")
    p.add_argument("--skewness", type=float, default=1.5)
    p.add_argument("--deadline", type=float, default=100.0, help="seconds a request has from its arrival")
    p.add_argument("--model-seconds", type=float, default=3.0, help="the mock model's time a call")
    p.add_argument("--sampled-latency", default=None, metavar="FILE",
                   help="each model call held to a latency drawn from this calibration (module text)")
    p.add_argument("--max-inflight", type=int, default=128, help="requests run at once; the others wait their turn")
    p.add_argument("--retry-to-deadline", action="store_true",
                   help="a request is tried until its deadline under every method, as task 8's are, not up to 3 "
                        "retries (tpcc_agents.py's TPCC_RETRY_TO_DEADLINE)")
    p.add_argument("--task8-retries", action="store_true",
                   help="a long transaction waits before a retry as task 8's do (1 ms, 1.5 times longer each time, up "
                        "to 2 s), and only the deadline cuts an attempt (tpcc_agents.py's TPCC_TASK8_RETRIES)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", default=None)
    p.set_defaults(func=point)

    p = commands.add_parser("summarize", help="summary.md from a directory's lines")
    p.add_argument("out_dir")
    p.set_defaults(func=summarize)

    args = parser.parse_args(argv)
    sampled = getattr(args, "sampled_latency", None)
    if sampled is not None and not Path(sampled).is_file():
        parser.error(f"--sampled-latency {sampled}: no such file")
    for rate in getattr(args, "rates", []) + [getattr(args, "agent_rate", 1), getattr(args, "oltp_rate", 1)]:
        if not rate > 0:
            parser.error("a rate must be positive")
    if getattr(args, "methods", None) is not None:
        bad = [m for m in args.methods if m not in LINES]
        if bad:
            parser.error(f"unknown methods {bad}")
        args.methods = args.methods or list(METHODS)
    return args


def main(argv: Optional[list[str]] = None) -> None:
    args = parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
