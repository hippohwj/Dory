"""CockroachConnector: OCC+MVCC backend extending PostgresConnector.

CockroachDB speaks the Postgres wire protocol so PostgresConnector's
read-side logic (run_query, preprocess_query, record normalization)
works unchanged. Differences:

  - Reads COCKROACH_* env vars (default port 26257)
  - Defaults to --insecure mode (user='root', no password)
  - On autocommit connections, sets SERIALIZABLE isolation per session.
    For the Phase 5d concurrency experiment's deferred-commit pattern,
    the TrialWorkspace bypasses this connector entirely and opens its
    own non-autocommit connection so each trial holds an open SI txn
    until commit/rollback.

Used by:
  - migrate_sqlite_to_postgres.py --target cockroach
  - ChatEnv when backend='cockroach'
  - Sanity smoke tests
"""
import os

import psycopg2

from crm_sandbox.env.postgres_connector import ORG_TO_DB, PostgresConnector


class CockroachConnector(PostgresConnector):
    def __init__(self, org_type="b2b", autocommit=True, serializable=True):
        assert org_type in ORG_TO_DB, (
            f"Unknown org_type: {org_type!r}. Expected one of {list(ORG_TO_DB)}."
        )
        dbname = ORG_TO_DB[org_type]
        print(f"Using {org_type} CockroachDB backend (database '{dbname}', "
              f"autocommit={autocommit}, serializable={serializable})")
        self.dbname = dbname
        self.org_type = org_type
        self.conn = psycopg2.connect(
            host=os.environ.get("COCKROACH_HOST", "localhost"),
            port=int(os.environ.get("COCKROACH_PORT", "26257")),
            user=os.environ.get("COCKROACH_USER", "root"),
            password=os.environ.get("COCKROACH_PASSWORD", ""),
            dbname=dbname,
        )
        self.conn.autocommit = autocommit
        if serializable and autocommit:
            # On an autocommit conn, SET SESSION CHARACTERISTICS applies
            # to all subsequent transactions on this session.
            with self.conn.cursor() as cur:
                cur.execute(
                    "SET SESSION CHARACTERISTICS AS TRANSACTION "
                    "ISOLATION LEVEL SERIALIZABLE"
                )


if __name__ == "__main__":
    # Smoke test: connect, run one query, print result.
    from dotenv import load_dotenv
    load_dotenv()

    cr = CockroachConnector(org_type="b2b")
    result, status = cr.run_query(
        "SELECT id, stagename, name FROM opportunity LIMIT 3"
    )
    if status == 0:
        print(f"Query failed: {result}")
    else:
        print(f"Got {len(result)} rows:")
        for row in result:
            print(f"  {row}")
    cr.close()
