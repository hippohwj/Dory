"""DoltgresConnector: extends PostgresConnector with Doltgres-specific
env vars + branch operations.

Doltgres speaks the Postgres wire protocol, so PostgresConnector's
run_query / preprocess_query / record-normalization logic works unchanged.
Differences:
  - Reads DOLTGRES_* env vars (default port 5433) so Doltgres can coexist
    with Postgres on the same host.
  - Optional `branch` ctor kwarg pins the connection to a specific branch
    via the dbname='dbname/branch_name' syntax (verified in Phase 5c-0
    probe). Without it, the connection lands on whatever the database's
    default branch is (usually 'main').
  - branch_create / branch_destroy / branch_list / branch_commit /
    active_branch wrap the Dolt SQL functions. SQL syntax was confirmed
    by scripts/pg-control/probe_doltgres_branching.py:
      - SELECT name FROM dolt_branches
      - SELECT dolt_branch('name', 'from_branch')
      - SELECT dolt_branch('-d', 'name')
      - SELECT active_branch()
      - SELECT dolt_add('-A'); SELECT dolt_commit('-m', 'msg')
    Note: must be SELECT, not CALL (Doltgres returned
    "Dolt stored procedure may only be invoked using SELECT").

Phase 5c uses these branch methods for the branch-per-trial
self-consistency pattern: each trial gets its own throwaway branch from
main, runs queries+UPDATEs in isolation, and the orchestrator drops all
trial branches at the end (decisions 6.2=C, 6.3=A, 6.4=B in the plan).
"""
import os

import psycopg2

from crm_sandbox.env.postgres_connector import ORG_TO_DB, PostgresConnector


class DoltgresConnector(PostgresConnector):
    def __init__(self, org_type="b2b", branch=None):
        assert org_type in ORG_TO_DB, (
            f"Unknown org_type: {org_type!r}. Expected one of {list(ORG_TO_DB)}."
        )
        dbname = ORG_TO_DB[org_type]
        # Branch pinning via dbname='dbname/branch_name' (Phase 5c-0 verified).
        # Stored on self.branch for debug / introspection.
        self.branch = branch
        if branch is not None:
            connect_dbname = f"{dbname}/{branch}"
            print(f"Using {org_type} Doltgres backend (database '{dbname}', branch '{branch}')")
        else:
            connect_dbname = dbname
            print(f"Using {org_type} Doltgres backend (database '{dbname}')")
        self.dbname = dbname
        self.org_type = org_type
        self.conn = psycopg2.connect(
            host=os.environ.get("DOLTGRES_HOST", "localhost"),
            port=int(os.environ.get("DOLTGRES_PORT", "5433")),
            user=os.environ.get("DOLTGRES_USER", "postgres"),
            password=os.environ.get("DOLTGRES_PASSWORD", ""),
            dbname=connect_dbname,
        )
        # Autocommit so a failed query doesn't poison subsequent calls
        # (same rationale as PostgresConnector).
        self.conn.autocommit = True

    # ── Branching API (Phase 5c-i) ──────────────────────────────────────

    def supports_branching(self):
        return True

    def branch_list(self):
        """Return list of branch names on the current database."""
        records, status = self.run_query("SELECT name FROM dolt_branches")
        if status == 0:
            raise RuntimeError(f"branch_list failed: {records}")
        return [r["name"] for r in records]

    def branch_create(self, name, from_branch="main"):
        """Create branch `name` forked from `from_branch`. Idempotent it is
        NOT: re-creating an existing branch returns an error from Doltgres."""
        sql = f"SELECT dolt_branch('{name}', '{from_branch}')"
        records, status = self.run_query(sql)
        if status == 0:
            raise RuntimeError(f"branch_create({name!r}, {from_branch!r}) failed: {records}")

    def branch_destroy(self, name):
        """Drop branch `name`. Cannot drop the currently-checked-out branch."""
        sql = f"SELECT dolt_branch('-d', '{name}')"
        records, status = self.run_query(sql)
        if status == 0:
            raise RuntimeError(f"branch_destroy({name!r}) failed: {records}")

    def branch_commit(self, message):
        """Stage all changes on the current branch and commit them.

        Used after the initial bulk migration so the new tables become part
        of main's committed history (without this, branches created from
        main inherit an empty state - confirmed by Phase 5c-0 probe).
        Single quotes in `message` are escaped via doubling.
        """
        records, status = self.run_query("SELECT dolt_add('-A')")
        if status == 0:
            raise RuntimeError(f"dolt_add failed: {records}")
        msg = message.replace("'", "''")
        records, status = self.run_query(f"SELECT dolt_commit('-m', '{msg}')")
        if status == 0:
            raise RuntimeError(f"dolt_commit failed: {records}")

    def active_branch(self):
        """Return the branch name this connection is pinned to."""
        records, status = self.run_query("SELECT active_branch()")
        if status == 0 or not records:
            return None
        return records[0].get("active_branch")


if __name__ == "__main__":
    # Smoke test: connect, run one query, print result.
    from dotenv import load_dotenv
    load_dotenv()

    dg = DoltgresConnector(org_type="b2b")
    print(f"active_branch={dg.active_branch()}")
    print(f"branches={dg.branch_list()}")
    result, status = dg.run_query(
        "SELECT id, stagename, name FROM opportunity LIMIT 3"
    )
    if status == 0:
        print(f"Query failed: {result}")
    else:
        print(f"Got {len(result)} rows:")
        for row in result:
            print(f"  {row}")
    dg.close()
