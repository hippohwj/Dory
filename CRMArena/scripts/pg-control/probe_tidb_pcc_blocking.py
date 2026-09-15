#!/usr/bin/env python3
"""Go/no-go probe for the live-LLM CC baseline experiment (09).

Validates the two transaction mechanics the experiment relies on, using a
throwaway `probe` database (nothing in crmarena_* is touched):

  1. PCC (pessimistic) blocking across a long held gap.
     A: BEGIN PESSIMISTIC; SELECT ... FOR UPDATE on row x; hold HOLD_S seconds
        (simulating an agent's multi-second reasoning while the lock is held).
     B: BEGIN PESSIMISTIC; SELECT ... FOR UPDATE on the same row x.
     Expectation: B BLOCKS for ~HOLD_S (until A commits) rather than erroring,
     proving 2PL serializes workers through the lock and that a raised
     innodb_lock_wait_timeout keeps them blocking instead of timing out.

  2. OCC (optimistic) commit conflict.
     A: BEGIN OPTIMISTIC; UPDATE row x.
     B: BEGIN OPTIMISTIC; UPDATE row x (non-blocking; writes buffer client-side).
     A COMMIT -> succeeds.  B COMMIT -> must fail with error 9007.
     Proving that two concurrent long-txn writers on a hot row produce exactly
     one winner and one abort (the OCC re-run / token-waste mechanism).

Decision:
  PCC blocks for ~HOLD_S  AND  OCC second commit fails 9007  -> GO.
"""
import threading
import time

import pymysql

HOLD_S = 4.0                 # how long A holds its lock / open txn
LOCK_WAIT_TIMEOUT_S = 3600   # raised so PCC blocks rather than timing out


def conn():
    return pymysql.connect(host='127.0.0.1', port=4000, user='root',
                           password='', autocommit=True)


def prep():
    c = conn()
    cur = c.cursor()
    cur.execute("CREATE DATABASE IF NOT EXISTS probe")
    cur.execute("USE probe")
    cur.execute("CREATE TABLE IF NOT EXISTS t "
                "(id VARCHAR(32) PRIMARY KEY, val VARCHAR(32))")
    cur.execute("REPLACE INTO t (id, val) VALUES ('x', 'orig')")
    c.close()


def probe_pcc_blocking():
    print(f"\n=== PCC blocking (hold {HOLD_S}s) ===")
    A, B = conn(), conn()
    for c in (A, B):
        cur = c.cursor()
        cur.execute("USE probe")
        cur.execute(f"SET SESSION innodb_lock_wait_timeout = {LOCK_WAIT_TIMEOUT_S}")

    A.cursor().execute("BEGIN PESSIMISTIC")
    A.cursor().execute("SELECT val FROM t WHERE id='x' FOR UPDATE")
    print(f"  A: holds FOR UPDATE lock on x; sleeping {HOLD_S}s (txn open)")

    res = {}

    def b_lock():
        cb = B.cursor()
        cb.execute("BEGIN PESSIMISTIC")
        t1 = time.perf_counter()
        try:
            cb.execute("SELECT val FROM t WHERE id='x' FOR UPDATE")
            res['waited_s'] = time.perf_counter() - t1
            res['outcome'] = 'acquired'
        except Exception as e:
            res['waited_s'] = time.perf_counter() - t1
            res['outcome'] = f"error: {type(e).__name__}: {str(e)[:80]}"

    th = threading.Thread(target=b_lock, daemon=True)
    th.start()
    time.sleep(HOLD_S)
    blocked_during_hold = th.is_alive()   # B must still be waiting while A holds
    A.rollback()                          # release -> B should now acquire
    th.join(10)
    waited = res.get('waited_s', 0.0)
    outcome = res.get('outcome', 'still-blocked')
    print(f"  B: blocked_during_hold={blocked_during_hold} "
          f"outcome={outcome} waited={waited:.2f}s")
    B.rollback()
    A.close(); B.close()
    # GO if B was blocked the whole time A held the lock, then acquired.
    return blocked_during_hold and outcome == 'acquired'


def probe_occ_conflict():
    print("\n=== OCC commit conflict ===")
    A, B = conn(), conn()
    for c in (A, B):
        c.cursor().execute("USE probe")
    A.cursor().execute("BEGIN OPTIMISTIC")
    B.cursor().execute("BEGIN OPTIMISTIC")
    A.cursor().execute("UPDATE t SET val='AAA' WHERE id='x'")
    B.cursor().execute("UPDATE t SET val='BBB' WHERE id='x'")
    print("  A,B: both buffered UPDATE on x (no blocking)")

    a_ok = b_ok = None
    b_code = None
    try:
        A.commit(); a_ok = True
    except Exception as e:
        a_ok = False
    try:
        B.commit(); b_ok = True
    except Exception as e:
        b_ok = False
        try:
            b_code = e.args[0]
        except Exception:
            b_code = None
    print(f"  A commit ok={a_ok} ; B commit ok={b_ok} (code={b_code})")
    A.close(); B.close()
    # GO if exactly one winner: A commits, B fails with write-conflict 9007.
    return a_ok and (not b_ok) and b_code == 9007


if __name__ == "__main__":
    prep()
    pcc = probe_pcc_blocking()
    occ = probe_occ_conflict()
    print("\n=== VERDICT ===")
    print(f"  PCC blocks across held gap: {pcc}")
    print(f"  OCC second commit -> 9007:  {occ}")
    if pcc and occ:
        print("  GO: pessimistic blocks across the long gap and optimistic")
        print("      aborts the loser at commit. Both CC mechanisms validated.")
    else:
        print("  NO-GO: a mechanism did not behave as required; investigate")
        print("         before trusting the 09 experiment results.")
