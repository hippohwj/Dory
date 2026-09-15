#!/usr/bin/env python3
"""Snapshot / restore opportunity stagenames on TiDB.

Helper for the live-LLM CC baseline experiment (09). The experiment driver
restores hot-set opportunities to their original ("wrong") stagenames between
datapoints automatically; this thin CLI exposes the same operations for manual
use (e.g. inspecting or resetting state between runs).

  snapshot <file> [--opp-ids a,b,c]   write {opp_id: stagename} JSON to <file>
                                       (default: all opportunities)
  restore  <file>                      restore stagenames from <file>

Connects to TiDB crmarena_b2b via the TIDB_* env vars (defaults 127.0.0.1:4000).
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from crm_sandbox.env.cc_connector import (  # noqa: E402
    TiDBReadConnector,
    snapshot_opp_stages,
    restore_opp_stages,
)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["snapshot", "restore"])
    p.add_argument("file")
    p.add_argument("--org", default="b2b", choices=["b2b", "b2c"])
    p.add_argument("--opp-ids", default=None,
                   help="snapshot: comma-separated opp ids (default: all)")
    args = p.parse_args()

    conn = TiDBReadConnector(org_type=args.org)
    path = pathlib.Path(args.file)
    try:
        if args.action == "snapshot":
            if args.opp_ids:
                ids = [x.strip() for x in args.opp_ids.split(",") if x.strip()]
            else:
                rows, status = conn.run_query("SELECT id FROM opportunity")
                ids = [r["id"] for r in rows] if status == 1 else []
            snap = snapshot_opp_stages(conn, ids)
            path.write_text(json.dumps(snap, indent=2, default=str))
            print(f"snapshot: wrote {len(snap)} stagenames -> {path}")
        else:
            snap = json.loads(path.read_text())
            n = restore_opp_stages(conn, snap)
            print(f"restore: restored {n}/{len(snap)} stagenames from {path}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
