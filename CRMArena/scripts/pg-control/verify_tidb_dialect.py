#!/usr/bin/env python3
"""Phase 2 dialect gate: verify captured (Postgres-flavored) trajectory SQL
runs against TiDB (MySQL dialect) after migration.

Loads the write-variant trajectories, collects every distinct SQL statement
that SUCCEEDED on Doltgres at capture time (status_at_capture == 1), and
executes each against TiDB crmarena_b2b inside an optimistic transaction that
is rolled back (so UPDATEs don't persist). Only capture-successful statements
are tested so we isolate dialect portability from agent-generated bad SQL.

Reports PASS/FAIL counts and shows any failures with the offending SQL.
"""
import json
import pathlib
import sys

import pymysql

# Reuse the exact SQL adaptation the TiDB workspace will apply at replay, so
# the gate tests precisely what replay does (single source of truth).
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))
from crm_sandbox.env.trial_workspace import adapt_sql_for_tidb  # noqa: E402

TRAJ_DIR = pathlib.Path("trajectories/wrong_stage_rectification_update/b2b")


def main():
    files = sorted(TRAJ_DIR.glob("*.json"))
    if not files:
        sys.exit(f"No trajectories in {TRAJ_DIR}")

    # distinct sql -> example task_id, keeping only capture-successful queries
    sqls = {}
    writes = 0
    for f in files:
        d = json.loads(f.read_text())
        for q in d["queries"]:
            if q.get("status_at_capture") != 1:
                continue
            s = q["sql"]
            if s not in sqls:
                sqls[s] = d["task_id"]
                if s.strip().upper().startswith(("UPDATE", "INSERT", "DELETE")):
                    writes += 1
    print(f"{len(files)} trajectories; {len(sqls)} distinct capture-successful "
          f"statements ({writes} writes, {len(sqls)-writes} reads)")

    conn = pymysql.connect(host="127.0.0.1", port=4000, user="root", password="",
                           database="crmarena_b2b", autocommit=True)
    ok = 0
    fails = []
    for s, tid in sqls.items():
        cur = conn.cursor()
        try:
            cur.execute("BEGIN OPTIMISTIC")
            cur.execute(adapt_sql_for_tidb(s))
            if cur.description:
                cur.fetchall()
            conn.rollback()    # discard any buffered write
            ok += 1
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            fails.append((s, f"{type(e).__name__}: {str(e)[:140]}"))
    conn.close()

    print(f"\nPASS: {ok}/{len(sqls)}")
    if fails:
        print(f"FAIL: {len(fails)}")
        for s, err in fails[:25]:
            print(f"  ERR {err}")
            print(f"      SQL: {s[:160]}")
        print("\n=> Dialect gate found failures; assess before building the backend.")
        sys.exit(1)
    else:
        print("All capture-successful statements executed cleanly on TiDB.")
        print("=> GO: SQL is dialect-portable; safe to build TiDBTrialWorkspace.")


if __name__ == "__main__":
    main()
