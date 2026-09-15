"""PostgresConnector: backend that uses Postgres + standard SQL instead
of Salesforce + SOQL.

Matches SalesforceConnector's public interface by convention (no shared
base class) so ChatEnv.step works unchanged:

    run_query(query) -> (records, 1) on success
                     -> (error_str, 0) on failure

Records are list-of-dicts with column names as keys.

org_type -> Postgres database mapping (set up by
scripts/pg-control/migrate_sqlite_to_postgres.py):

    "b2b"      -> crmarena_b2b
    "b2c"      -> crmarena_b2c
    "original" -> crmarena_original

Connection parameters come from env vars (set in .env):
    POSTGRES_HOST, POSTGRES_PORT, POSTGRES_USER, POSTGRES_PASSWORD

This connector is registered in Phase 3 of BACKEND_MIGRATION_PLAN via a
small dispatch in ChatEnv (`if backend == 'postgres': PostgresConnector(...)`);
Phase 2 just adds this file alongside SalesforceConnector without
touching any existing code paths.
"""
import os
import re

import pandas as pd
import psycopg2
import psycopg2.extras


ORG_TO_DB = {
    "b2b":      "crmarena_b2b",
    "b2c":      "crmarena_b2c",
    "original": "crmarena_original",
}


class PostgresConnector:
    def __init__(self, org_type: str = "b2b"):
        assert org_type in ORG_TO_DB, (
            f"Unknown org_type: {org_type!r}. Expected one of {list(ORG_TO_DB)}."
        )
        dbname = ORG_TO_DB[org_type]
        print(f"Using {org_type} Postgres backend (database '{dbname}')")
        self.dbname = dbname
        self.org_type = org_type
        self.conn = psycopg2.connect(
            host=os.environ.get("POSTGRES_HOST", "localhost"),
            port=int(os.environ.get("POSTGRES_PORT", "5432")),
            user=os.environ.get("POSTGRES_USER", "postgres"),
            password=os.environ.get("POSTGRES_PASSWORD", ""),
            dbname=dbname,
        )
        # Autocommit: every SELECT runs as its own implicit transaction so a
        # failed query doesn't leave a dangling transaction that poisons
        # subsequent calls (which would happen with the default
        # READ_COMMITTED isolation + explicit transactions).
        self.conn.autocommit = True

    def preprocess_query(self, query: str) -> str:
        """Strip ```sql code fences if present (mirrors
        SalesforceConnector.preprocess_query). LLMs occasionally wrap their
        SQL in markdown code fences; this normalizes them away."""
        pattern1 = r'```(?:sql|SQL)?([\S\s]+?)```'
        pattern2 = r'```([\S\s]+?)```'
        matches = (
            re.findall(pattern1, query, re.DOTALL)
            + re.findall(pattern2, query, re.DOTALL)
        )
        if matches:
            query = " ".join(matches[0].split())
        return query

    def run_query(self, query, return_df: bool = False):
        """Execute a SQL query.

        Returns:
            (records, 1) on success - records is a list of dicts.
            (error_str, 0) on failure - error_str is a human-readable message.

        The (records, status) shape matches SalesforceConnector exactly so
        ChatEnv.step doesn't need to special-case backends.
        """
        query = self.preprocess_query(query)
        try:
            cur = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(query)
            # Non-SELECT statements (DDL, DML) won't populate cur.description.
            # For the read-only Phase 2-4 use case, this just means an empty
            # result set; future write extensions can refine the handling.
            if cur.description is None:
                cur.close()
                return [], 1
            rows = cur.fetchall()
            cur.close()
            # RealDictRow is dict-like; convert to plain dict for clean
            # JSON serialization in downstream logs.
            records = [dict(r) for r in rows]
        except psycopg2.Error as e:
            # Postgres errors carry a SQLSTATE (e.pgcode) and human message
            # (e.pgerror). Format similarly to Salesforce's
            # "ERRORCODE: message" so error surface looks consistent.
            code = getattr(e, "pgcode", None) or type(e).__name__
            msg = (getattr(e, "pgerror", None) or str(e)).strip()
            return f"{code}: {msg}", 0
        except Exception as e:
            # Catch-all for non-psycopg2 errors (encoding issues, etc.)
            return f"{type(e).__name__}: {e}", 0

        if not records:
            return [], 1

        # Drop columns that are all-None across every returned row.
        # Matches SalesforceConnector behavior - keeps observations compact
        # by hiding fields that aren't populated in this slice of data.
        keys = list(records[0].keys())
        all_none_keys = [
            k for k in keys
            if all(r.get(k) is None for r in records)
        ]
        if all_none_keys:
            records = [
                {k: v for k, v in r.items() if k not in all_none_keys}
                for r in records
            ]

        if return_df:
            return pd.DataFrame(records), 1
        return records, 1

    def close(self):
        """Close the underlying connection. Not normally needed because
        connections are reused across many queries within one experiment
        run; provided for cleanup hooks."""
        if self.conn and not self.conn.closed:
            self.conn.close()

    def supports_branching(self):
        """Whether this connector exposes branch_* methods. False for plain
        Postgres; True for DoltgresConnector. The self-consistency driver
        uses this to decide whether to run branch-per-trial."""
        return False


if __name__ == "__main__":
    # Smoke test: connect, run one query, print result.
    from dotenv import load_dotenv
    load_dotenv()

    pg = PostgresConnector(org_type="b2b")
    result, status = pg.run_query(
        "SELECT id, stagename, name FROM opportunity LIMIT 3"
    )
    if status == 0:
        print(f"Query failed: {result}")
    else:
        print(f"Got {len(result)} rows:")
        for row in result:
            print(f"  {row}")
    pg.close()
