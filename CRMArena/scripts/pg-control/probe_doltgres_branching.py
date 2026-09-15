#!/usr/bin/env python3
"""Phase 5c-0 probe: empirically verify Doltgres branching SQL + connection
behavior so the Phase 5c implementation doesn't have to guess.

What this probes:
  Q1: Exact SQL syntax for create / list / destroy branches.
  Q2: Does psycopg2 accept dbname='crmarena_b2b/branch_name' to pin a
      connection to a specific branch?
  Q3: Are concurrent connections to different branches actually isolated
      (writes on one branch don't show up on another)?
  Q4: Bonus - what does the active-branch SQL function return?

Safe to re-run: every probe creates and destroys a branch named
'probe_<random6hex>' that doesn't collide with anything.

Usage:
    .venv/bin/python3 scripts/pg-control/probe_doltgres_branching.py

Then paste the entire output (stdout) back into chat. The output tells
the design of:
  - DoltgresConnector.__init__(branch=...)
  - DoltgresConnector.branch_create / branch_destroy / branch_list
  - whether the SC driver can parallelize trials
"""
import os
import pathlib
import secrets
import sys

# Self-bootstrap
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

import psycopg2  # noqa: E402
import psycopg2.extras  # noqa: E402


PROBE_ID = secrets.token_hex(3)
PROBE_BRANCH = f"probe_{PROBE_ID}"
TEST_OPP_ID = "006Wt000007B9YhIAK"  # same row we've been working with


def get_conn(dbname="crmarena_b2b"):
    return psycopg2.connect(
        host=os.environ.get("DOLTGRES_HOST", "localhost"),
        port=int(os.environ.get("DOLTGRES_PORT", "5433")),
        user=os.environ.get("DOLTGRES_USER", "postgres"),
        password=os.environ.get("DOLTGRES_PASSWORD", ""),
        dbname=dbname,
    )


def try_sql(conn, sql, label):
    """Run a SQL statement, print success or specific error. Returns rows or None on failure."""
    print(f"  [{label}]")
    print(f"  > {sql}")
    try:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(sql)
        if cur.description:
            rows = cur.fetchall()
            preview = [dict(r) for r in rows[:5]]
            print(f"  OK ({len(rows)} rows): {preview}")
            cur.close()
            return rows
        cur.close()
        print(f"  OK (no result set)")
        return []
    except Exception as e:
        print(f"  FAIL: {type(e).__name__}: {str(e).strip()}")
        return None


def try_sql_variants(conn, label, *sqls):
    """Try each SQL variant until one works. Returns the successful SQL string or None."""
    print(f"\n  Trying variants for: {label}")
    for sql in sqls:
        result = try_sql(conn, sql, f"variant")
        if result is not None:
            print(f"  -> winning variant: {sql!r}")
            return sql
    print(f"  -> NO variant worked for {label}")
    return None


def main():
    print(f"=== Doltgres branching probe (branch: {PROBE_BRANCH}) ===\n")

    # ---- Step 1: Initial connection + list branches ----
    print("=== Step 1: Connect to crmarena_b2b (default branch) and list branches ===")
    try:
        conn = get_conn("crmarena_b2b")
        conn.autocommit = True
        print(f"  OK: connected to crmarena_b2b on default branch")
    except Exception as e:
        print(f"  FAIL: can't connect: {e}")
        sys.exit(1)

    list_sql = try_sql_variants(
        conn, "list branches",
        "SELECT name FROM dolt_branches",
        "SELECT * FROM dolt_branches",
        "SELECT name FROM dolt.branches",
        "CALL dolt_branch('--list')",
    )

    # ---- Step 2: Create a probe branch ----
    print(f"\n=== Step 2: Create branch '{PROBE_BRANCH}' from main ===")
    create_sql = try_sql_variants(
        conn, "create branch from main",
        f"CALL dolt_branch('{PROBE_BRANCH}')",
        f"CALL dolt_branch('{PROBE_BRANCH}', 'main')",
        f"SELECT dolt_branch('{PROBE_BRANCH}')",
        f"SELECT dolt_branch('{PROBE_BRANCH}', 'main')",
    )

    # Verify it shows up
    if list_sql:
        print(f"\n  Verifying branch list now includes '{PROBE_BRANCH}':")
        try_sql(conn, list_sql, "re-list after create")

    # ---- Step 3: psycopg2 + dbname/branch syntax ----
    print(f"\n=== Step 3: Connect with dbname='crmarena_b2b/{PROBE_BRANCH}' ===")
    branch_conn = None
    try:
        branch_conn = get_conn(f"crmarena_b2b/{PROBE_BRANCH}")
        branch_conn.autocommit = True
        print(f"  OK: psycopg2 accepted branch-suffixed dbname")
    except Exception as e:
        print(f"  FAIL: {type(e).__name__}: {str(e).strip()}")
        print(f"  -> will need CALL dolt_checkout() per-session instead")

    if branch_conn:
        # Try to confirm we're on the right branch
        print(f"\n  Probing active-branch indicator:")
        for sql in [
            "SELECT active_branch()",
            "SELECT dolt_current_branch()",
            "SELECT name FROM dolt.status",
            "SELECT * FROM dolt_branches WHERE name = current_database()",
        ]:
            try_sql(branch_conn, sql, "active-branch indicator")

    # ---- Step 4: Concurrent isolation test (the critical one) ----
    print(f"\n=== Step 4: Concurrent isolation test ===")
    print(f"  Two connections: A on branch '{PROBE_BRANCH}', B on 'main'.")
    print(f"  UPDATE name on A, verify B doesn't see it.\n")

    main_conn = None
    try:
        main_conn = get_conn("crmarena_b2b/main")
        main_conn.autocommit = True
        print(f"  OK: opened second connection on 'main' branch")
    except Exception as e:
        print(f"  FAIL: can't open main-branch conn: {e}")
        # Try without the explicit /main suffix
        try:
            main_conn = get_conn("crmarena_b2b")
            main_conn.autocommit = True
            print(f"  OK: opened second connection on default (assumed 'main')")
        except Exception as e2:
            print(f"  FAIL again: {e2}")

    if branch_conn and main_conn:
        # Read original name from both
        cur = branch_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(f"SELECT name FROM opportunity WHERE id = '{TEST_OPP_ID}'")
        row = cur.fetchone()
        original_branch = row["name"] if row else None
        cur.close()

        cur = main_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(f"SELECT name FROM opportunity WHERE id = '{TEST_OPP_ID}'")
        row = cur.fetchone()
        original_main = row["name"] if row else None
        cur.close()

        print(f"  Initial names: branch={original_branch!r}, main={original_main!r}")

        # UPDATE on branch
        new_name = f"PROBE_{PROBE_ID}_modified"
        try:
            cur = branch_conn.cursor()
            cur.execute(
                f"UPDATE opportunity SET name = '{new_name}' WHERE id = '{TEST_OPP_ID}'"
            )
            cur.close()
            print(f"  UPDATE on branch succeeded")
        except Exception as e:
            print(f"  UPDATE on branch FAILED: {e}")

        # Re-read on both
        cur = branch_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(f"SELECT name FROM opportunity WHERE id = '{TEST_OPP_ID}'")
        row = cur.fetchone()
        post_branch = row["name"] if row else None
        cur.close()

        cur = main_conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(f"SELECT name FROM opportunity WHERE id = '{TEST_OPP_ID}'")
        row = cur.fetchone()
        post_main = row["name"] if row else None
        cur.close()

        print(f"  After UPDATE: branch={post_branch!r}, main={post_main!r}")

        if post_branch == new_name and post_main == original_main:
            print(f"  RESULT: branches ARE isolated. write on branch did not leak to main.")
        elif post_branch == new_name and post_main == new_name:
            print(f"  RESULT: branches NOT isolated. write on branch leaked to main.")
        else:
            print(f"  RESULT: unexpected state. needs investigation.")

        # Reset the branch back to original (defensive — we drop it anyway, but)
        try:
            cur = branch_conn.cursor()
            cur.execute(
                f"UPDATE opportunity SET name = %s WHERE id = '{TEST_OPP_ID}'",
                (original_branch,),
            )
            cur.close()
        except Exception:
            pass

    if branch_conn:
        branch_conn.close()
    if main_conn:
        main_conn.close()

    # ---- Step 5: Drop the probe branch ----
    print(f"\n=== Step 5: Drop branch '{PROBE_BRANCH}' ===")
    try_sql_variants(
        conn, "drop branch",
        f"CALL dolt_branch('-d', '{PROBE_BRANCH}')",
        f"CALL dolt_branch('--delete', '{PROBE_BRANCH}')",
        f"SELECT dolt_branch('-d', '{PROBE_BRANCH}')",
        f"CALL dolt_branch('-D', '{PROBE_BRANCH}')",  # force delete
    )

    if list_sql:
        print(f"\n  Verifying branch list no longer contains '{PROBE_BRANCH}':")
        try_sql(conn, list_sql, "re-list after drop")

    conn.close()

    print(f"\n=== Probe complete. ===")
    print(f"Paste the entire output above into chat.")
    print(f"It tells the Phase 5c implementation:")
    print(f"  - which 'list branches' SQL works")
    print(f"  - which 'create branch' SQL works")
    print(f"  - whether psycopg2 dbname='dbname/branch' is supported")
    print(f"  - whether concurrent branches are actually isolated")
    print(f"  - which 'drop branch' SQL works")


if __name__ == "__main__":
    main()
