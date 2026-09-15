"""Transactional TiDB connectors for the live-LLM concurrency-control (CC)
baseline experiment (scripts/09_cc_live_experiment.py).

This is ADDITIVE infrastructure that runs parallel to TiDBTrialWorkspace; it
does NOT modify or reuse the branch-per-trial winner-only-commit model in
trial_workspace.py / 08b. Where 08b measures *branching overhead* under a
self-consistency replay (only trial 0 commits, so there is no real
contention), this module runs N independent *live* agents that ALL commit to
the same shared rows, so contention between concurrent workflows is real and
measurable - mirroring the AoDBench long-transaction-vs-saga benchmark.

Three concurrency-control strategies wrap the SAME live agent's DB calls. The
agent (model, prompts, temperature) is identical across all three; only the
transaction wrapping differs:

  occ  - Long transaction, TiDB OPTIMISTIC. ``BEGIN OPTIMISTIC`` at workflow
         start; every agent query runs in one txn; ``COMMIT`` only after the
         agent finishes the whole task. Write-write conflicts on a hot
         opportunity row are detected at commit (error 9007) -> the driver
         re-runs the entire workflow, including its LLM calls. Aborts waste
         tokens.

  pcc  - Long transaction, TiDB PESSIMISTIC. ``BEGIN PESSIMISTIC`` then the
         target opportunity row is locked up-front via ``SELECT ... FOR
         UPDATE`` so the lock is held across the agent's multi-second
         reasoning (the faithful 2PL analog of reserving inventory before a
         long external step). Concurrent workers block instead of aborting.

  saga - No long transaction. Each agent DB call auto-commits as its own
         statement (the opportunity UPDATE commits in milliseconds and
         releases its lock immediately). The UPDATE is paired with a
         compensation (restore the previous stagename) that abort_workflow()
         runs if the workflow fails. No locks are held across reasoning.

The connector contract matches SalesforceConnector/PostgresConnector by
convention: ``run_query(query) -> (records, 1)`` on success,
``(err_str, 0)`` on failure, with records a list-of-dicts. ChatEnv.step and
the db_state_match reward path therefore work unchanged. For occ/pcc the
reward-check SELECT issued by ChatEnv._db_state_match_reward runs inside the
still-open transaction (read-your-own-writes), so it observes the agent's
buffered UPDATE; the driver then commits, and counts the workflow successful
only if the commit lands.
"""
import os
import re

from crm_sandbox.env.trial_workspace import adapt_sql_for_tidb

try:
    import pymysql
    import pymysql.cursors
    from pymysql.constants import CLIENT as _CLIENT
except ImportError:                      # TiDB backend is optional
    pymysql = None
    _CLIENT = None


ORG_TO_DB = {
    "b2b":      "crmarena_b2b",
    "b2c":      "crmarena_b2c",
    "original": "crmarena_original",
}

# TiDB / MySQL error codes the driver reacts to.
ERR_WRITE_CONFLICT    = 9007    # optimistic commit: another txn wrote the key
ERR_LOCK_WAIT_TIMEOUT = 1205    # pessimistic: waited too long for a lock
ERR_DEADLOCK          = 1213    # pessimistic: deadlock detected
_CONFLICT_CODES = {ERR_WRITE_CONFLICT, ERR_LOCK_WAIT_TIMEOUT, ERR_DEADLOCK}

_UPDATE_OPP_RE = re.compile(r"^\s*UPDATE\s+opportunity\b", re.IGNORECASE)

# The wrong_stage_rectification_update task only needs SELECT and UPDATE. Block
# destructive DML so a confused agent cannot corrupt the shared fixture - a
# prior run's agent issued `DELETE FROM opportunity WHERE id=...`, which
# committed and permanently removed a hot-set row, silently zeroing out that
# opportunity's contention in every subsequent run.
_DESTRUCTIVE_RE = re.compile(
    r"^\s*(DELETE|DROP|TRUNCATE|ALTER|REPLACE)\b", re.IGNORECASE)
_DESTRUCTIVE_MSG = ("ERROR: destructive statements "
                    "(DELETE/DROP/TRUNCATE/ALTER/REPLACE) are not permitted for "
                    "this task; use SELECT and UPDATE only.")


def _tidb_connect(org_db, autocommit=True):
    if pymysql is None:
        raise RuntimeError("pymysql is required for the TiDB backend "
                           "(.venv/bin/pip install pymysql)")
    return pymysql.connect(
        host=os.environ.get("TIDB_HOST", "127.0.0.1"),
        port=int(os.environ.get("TIDB_PORT", "4000")),
        user=os.environ.get("TIDB_USER", "root"),
        password=os.environ.get("TIDB_PASSWORD", ""),
        database=org_db,
        autocommit=autocommit,
        cursorclass=pymysql.cursors.DictCursor,
        # CLIENT_FOUND_ROWS: make rowcount report MATCHED rows, not CHANGED
        # rows. An UPDATE of a row to the value it already holds then reports
        # rows_affected=1 (matched) instead of 0, so a serialized worker that
        # arrives to an already-corrected row gets a clean "success" signal
        # rather than "0 rows -> did it work?", which was sending agents into a
        # re-determine/re-update loop under PCC drift. A truly missing row still
        # matches 0 -> stays a real "not found" signal.
        client_flag=(_CLIENT.FOUND_ROWS if _CLIENT else 0),
    )


def err_code(exc):
    """Best-effort extraction of a MySQL/TiDB numeric error code."""
    try:
        return exc.args[0]
    except Exception:
        return None


def _preprocess_query(query):
    """Strip ```sql code fences (mirrors PostgresConnector.preprocess_query)."""
    pattern1 = r'```(?:sql|SQL)?([\S\s]+?)```'
    pattern2 = r'```([\S\s]+?)```'
    matches = (re.findall(pattern1, query, re.DOTALL)
               + re.findall(pattern2, query, re.DOTALL))
    if matches:
        query = " ".join(matches[0].split())
    return query


def _write_ack(cur):
    """Success confirmation for a non-SELECT statement (UPDATE/INSERT/DELETE).

    Returning an explicit ack (with rows_affected) instead of an empty list
    gives the agent closure. An empty ``[]`` is indistinguishable from a SELECT
    that matched no rows, which led agents to misread a *committed* UPDATE as a
    failure and re-issue it in a loop (up to 16x, holding the pcc lock the whole
    time). See results/cc_live/run_20260728_205926/cc-live-r3-analysis.md.

    (`rows_affected` reports MATCHED rows - the connection sets
    CLIENT_FOUND_ROWS - so a redundant UPDATE to the same value reports 1, not
    0, giving a clean success signal; a genuinely missing row reports 0.)"""
    return [{"result": "success", "rows_affected": cur.rowcount}]


def _process_records(records):
    """Mirror PostgresConnector: drop all-None columns so the live agent sees
    the same compact observation shape it saw during the Doltgres capture
    runs - keeping temperature-0 decisions reproducible across backends."""
    if not records:
        return []
    records = [dict(r) for r in records]
    keys = list(records[0].keys())
    all_none = [k for k in keys if all(r.get(k) is None for r in records)]
    if all_none:
        records = [
            {k: v for k, v in r.items() if k not in all_none}
            for r in records
        ]
    return records


class TiDBReadConnector:
    """Plain autocommit TiDB connector used for variant derivation, hot-set
    selection, and snapshot/restore of opportunity stagenames. run_query
    matches the PostgresConnector contract so derive_update_variants() can
    use it unchanged."""

    def __init__(self, org_type="b2b"):
        assert org_type in ORG_TO_DB, f"Unknown org_type: {org_type!r}"
        self.org_type = org_type
        self.org_db = ORG_TO_DB[org_type]
        self.conn = _tidb_connect(self.org_db, autocommit=True)

    def run_query(self, query, return_df=False):
        sql = adapt_sql_for_tidb(_preprocess_query(query))
        if _DESTRUCTIVE_RE.match(sql):
            return _DESTRUCTIVE_MSG, 0
        try:
            with self.conn.cursor() as cur:
                cur.execute(sql)
                if cur.description is None:
                    return _write_ack(cur), 1
                rows = cur.fetchall()
        except Exception as e:
            return f"{type(e).__name__}: {e}", 0
        return _process_records(rows), 1

    def run_write(self, sql, params=None):
        """Execute a parameterized write (UPDATE) and report success."""
        try:
            with self.conn.cursor() as cur:
                cur.execute(sql, params)
            return True
        except Exception:
            return False

    def close(self):
        if self.conn and self.conn.open:
            self.conn.close()

    def supports_branching(self):
        return False


class TransactionalTiDBConnector:
    """Per-workflow connector that wraps the live agent's DB calls under one
    of the three CC strategies (occ / pcc / saga). One instance per workflow;
    begin_workflow()/commit_workflow()/abort_workflow() may be called multiple
    times across retries on the same connection."""

    def __init__(self, org_type="b2b", mode="saga", opp_id=None,
                 lock_wait_timeout_s=3600):
        assert mode in ("occ", "pcc", "saga"), f"bad mode {mode!r}"
        assert org_type in ORG_TO_DB, f"Unknown org_type: {org_type!r}"
        self.org_type = org_type
        self.org_db = ORG_TO_DB[org_type]
        self.mode = mode
        self.opp_id = opp_id
        self.lock_wait_timeout_s = lock_wait_timeout_s
        self.conn = _tidb_connect(self.org_db, autocommit=True)
        # per-workflow state (reset each begin_workflow)
        self.last_error = None
        self.last_error_code = None
        self.commit_conflict = False
        self._opp_modified = False
        self._old_stage = None
        self.compensations = 0
        if mode == "pcc":
            # Block (don't time out) while waiting for a lock held across the
            # holder's long reasoning. Faithful 2PL: workers queue, no aborts.
            try:
                with self.conn.cursor() as cur:
                    cur.execute(
                        f"SET SESSION innodb_lock_wait_timeout = "
                        f"{int(lock_wait_timeout_s)}"
                    )
            except Exception:
                pass

    def begin_workflow(self):
        """Open the workflow transaction. For pcc this may BLOCK here until
        the target opportunity's row lock is free (intended 2PL behavior)."""
        self.last_error = None
        self.last_error_code = None
        self.commit_conflict = False
        self._opp_modified = False
        if self.mode == "occ":
            with self.conn.cursor() as cur:
                cur.execute("BEGIN OPTIMISTIC")
        elif self.mode == "pcc":
            with self.conn.cursor() as cur:
                cur.execute("BEGIN PESSIMISTIC")
                if self.opp_id:
                    # Pre-acquire the row lock so it is held across the
                    # agent's reasoning, not just during the UPDATE statement.
                    cur.execute(
                        "SELECT stagename FROM opportunity WHERE id=%s "
                        "FOR UPDATE",
                        (self.opp_id,),
                    )
                    cur.fetchall()
        elif self.mode == "saga":
            # autocommit per statement; capture the old stage for compensation
            if self.opp_id:
                with self.conn.cursor() as cur:
                    cur.execute(
                        "SELECT stagename FROM opportunity WHERE id=%s",
                        (self.opp_id,),
                    )
                    row = cur.fetchone()
                    self._old_stage = row["stagename"] if row else None

    def run_query(self, query, return_df=False):
        sql = adapt_sql_for_tidb(_preprocess_query(query))
        if _DESTRUCTIVE_RE.match(sql):
            return _DESTRUCTIVE_MSG, 0
        try:
            with self.conn.cursor() as cur:
                cur.execute(sql)
                if _UPDATE_OPP_RE.match(sql):
                    self._opp_modified = True
                    # value-in-ack: read the resulting stagename back (in-txn,
                    # so read-your-own-writes) and return it with the success
                    # confirmation, so the agent sees "the row is now at X" and
                    # doesn't need to re-verify / re-update in a loop.
                    ack = {"result": "success", "rows_affected": cur.rowcount}
                    if self.opp_id:
                        cur.execute(
                            "SELECT stagename FROM opportunity WHERE id=%s",
                            (self.opp_id,))
                        row = cur.fetchone()
                        if row:
                            ack["stagename"] = row.get("stagename")
                    return [ack], 1
                if cur.description is None:
                    return _write_ack(cur), 1
                rows = cur.fetchall()
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            self.last_error_code = err_code(e)
            return self.last_error, 0
        return _process_records(rows), 1

    def commit_workflow(self):
        """Commit the workflow's writes. Returns True on success, False on a
        concurrency conflict / commit error (caller aborts + retries). saga
        has nothing to commit (each statement already auto-committed)."""
        if self.mode == "saga":
            return True
        try:
            self.conn.commit()
            return True
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {e}"
            self.last_error_code = err_code(e)
            self.commit_conflict = err_code(e) in _CONFLICT_CODES
            try:
                self.conn.rollback()
            except Exception:
                pass
            return False

    def abort_workflow(self):
        """Undo the workflow. occ/pcc: ROLLBACK. saga: run the compensation to
        restore the opportunity's previous stagename (the UPDATE has already
        committed independently)."""
        if self.mode == "saga":
            if self._opp_modified and self.opp_id is not None:
                try:
                    with self.conn.cursor() as cur:
                        cur.execute(
                            "UPDATE opportunity SET stagename=%s WHERE id=%s",
                            (self._old_stage, self.opp_id),
                        )
                    self.compensations += 1
                except Exception as e:
                    self.last_error = f"compensation failed: {e}"
        else:
            try:
                self.conn.rollback()
            except Exception:
                pass

    def close(self):
        if self.conn and self.conn.open:
            try:
                self.conn.rollback()
            except Exception:
                pass
            self.conn.close()

    def supports_branching(self):
        return False


# ── snapshot / restore helpers ──────────────────────────────────────────
# Between datapoints the driver restores each hot-set opportunity's stagename
# to its original ("wrong") value so every (mode, N) datapoint starts from an
# identical workload and the agent's UPDATE is always meaningful.

def snapshot_opp_stages(read_conn, opp_ids):
    """Return {opp_id: current stagename} for the given opportunity ids."""
    out = {}
    for oid in opp_ids:
        rows, status = read_conn.run_query(
            f"SELECT stagename FROM opportunity WHERE id = '{oid}'"
        )
        if status == 1 and rows:
            out[oid] = rows[0].get("stagename")
    return out


def restore_opp_stages(read_conn, stage_map):
    """Restore stagenames from a snapshot dict. Returns count restored."""
    n = 0
    for oid, stage in stage_map.items():
        if read_conn.run_write(
            "UPDATE opportunity SET stagename=%s WHERE id=%s", (stage, oid)
        ):
            n += 1
    return n
