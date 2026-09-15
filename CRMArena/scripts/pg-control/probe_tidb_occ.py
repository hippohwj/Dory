#!/usr/bin/env python3
"""Go/no-go probe: does TiDB optimistic mode allow non-blocking concurrent
same-row UPDATEs? (Phase 5d true-OCC baseline evaluation.)

Mirrors the CockroachDB 2-connection probe that proved CockroachDB serializes
same-row writes even with buffered_writes on. Here we run the same-row
two-writer test under BOTH modes:
  - pessimistic (control): B SHOULD block on A's lock  -> validates the test
  - optimistic  (target):  B should NOT block (writes buffer client-side;
                           conflict detection deferred to commit)
Nothing is committed; both transactions roll back, so no data persists.

Decision:
  pessimistic serialized  AND  optimistic non-blocking  -> GO (build TiDB backend)
  optimistic also serialized                            -> NO-GO
  pessimistic NOT serialized                            -> probe invalid (control failed)
"""
import threading
import time

import pymysql


def conn():
    # autocommit=True + explicit BEGIN OPTIMISTIC/PESSIMISTIC so we control the
    # txn boundary and mode explicitly without pymysql's implicit txn mgmt.
    return pymysql.connect(host='127.0.0.1', port=4000, user='root',
                           password='', autocommit=True)


def prep():
    c = pymysql.connect(host='127.0.0.1', port=4000, user='root',
                        password='', autocommit=True)
    cur = c.cursor()
    cur.execute("CREATE DATABASE IF NOT EXISTS probe")
    cur.execute("USE probe")
    cur.execute("CREATE TABLE IF NOT EXISTS t "
                "(id VARCHAR(32) PRIMARY KEY, val VARCHAR(32))")
    cur.execute("REPLACE INTO t (id, val) VALUES ('x', 'orig')")
    c.close()


def classify(outcome, detail):
    """Map a raw B-outcome to serialized / nonblocking / other."""
    if outcome == 'returned':
        return 'nonblocking'
    if outcome == 'blocked':
        return 'serialized'
    if outcome == 'error':
        d = detail.lower()
        if any(k in d for k in ('lock', 'conflict', 'timeout', 'wait', 'deadlock')):
            return 'serialized'   # waited then failed = it WAS serialized
        return 'other'
    return 'other'


def run_probe(mode):
    print(f"\n=== mode={mode} ===")
    A, B = conn(), conn()
    for c in (A, B):
        c.cursor().execute("USE probe")
    A.cursor().execute(f"BEGIN {mode.upper()}")
    B.cursor().execute(f"BEGIN {mode.upper()}")

    t0 = time.perf_counter()
    A.cursor().execute("UPDATE t SET val='AAA' WHERE id='x'")
    print(f"  A: UPDATE returned in {time.perf_counter()-t0:.3f}s (txn open, not committed)")

    res = {}

    def b_update():
        cb = B.cursor()
        t1 = time.perf_counter()
        try:
            cb.execute("UPDATE t SET val='BBB' WHERE id='x'")
            res['outcome'] = 'returned'
            res['detail'] = f"returned in {time.perf_counter()-t1:.3f}s"
        except Exception as e:
            res['outcome'] = 'error'
            res['detail'] = f"{type(e).__name__}: {str(e)[:100]}"

    th = threading.Thread(target=b_update, daemon=True)
    th.start()
    th.join(6)
    # Capture the verdict NOW, before releasing A, so a late-unblocking B
    # thread can't overwrite our reading.
    if th.is_alive():
        outcome, detail = 'blocked', 'still waiting after 6s'
    else:
        outcome, detail = res.get('outcome', 'other'), res.get('detail', '')
    verdict = classify(outcome, detail)
    print(f"  B: {outcome} ({detail})  ->  {verdict}")

    # Release: rollback A (unblocks a waiting B), then B.
    try:
        A.rollback()
    except Exception:
        pass
    try:
        B.rollback()
    except Exception:
        pass
    A.close()
    B.close()
    return verdict


if __name__ == "__main__":
    prep()
    pess = run_probe('pessimistic')
    opt = run_probe('optimistic')

    print("\n=== VERDICT ===")
    print(f"  pessimistic (control): {pess}")
    print(f"  optimistic  (target):  {opt}")
    if pess == 'serialized' and opt == 'nonblocking':
        print("  GO: optimistic mode allows non-blocking concurrent same-row writes.")
        print("      -> TiDB-optimistic gives the true-OCC speculation CockroachDB could not.")
    elif opt == 'serialized':
        print("  NO-GO: optimistic mode ALSO serializes same-row writes.")
        print("      -> TiDB won't give us true-OCC speculation; stop and reassess.")
    else:
        print("  INVALID: control (pessimistic) did not block as expected.")
        print("      -> probe is unreliable; investigate before trusting any result.")
