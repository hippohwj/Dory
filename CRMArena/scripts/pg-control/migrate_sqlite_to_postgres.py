#!/usr/bin/env python3
"""Migrate SQLite dumps to a Postgres-protocol backend (Postgres or Doltgres).

Phase 1 of BACKEND_MIGRATION_PLAN added the Postgres path; Phase 5a extended
this script with --target doltgres so Doltgres (Dolt's Postgres-protocol
fork) can be populated using the same logic.

Reads local_data/*.db (the SQLite snapshots of the Salesforce Orgs),
creates the destination databases (crmarena_b2b, crmarena_b2c,
crmarena_original) if they don't exist, then bulk-copies every table
with lowercased table and column names. Adds primary keys on `id` and
indexes on common filter columns afterward.

Idempotent: if_exists='replace' drops and recreates each destination
table, so re-running gives the same end state. Database creation is also
idempotent (CREATE only if not present).

## Setup (Postgres path)

1. Start Postgres (local Docker is the simplest option):
       ./scripts/pg-control/start_postgres.sh
       # OR manually:
       docker run -d --name crmarena-pg \\
           -e POSTGRES_PASSWORD=crmarena -p 5432:5432 postgres:16

2. Set POSTGRES_* env vars in .env (defaults in .env.example).

3. Install the deps (one-time):
       .venv/bin/pip install psycopg2-binary SQLAlchemy

4. Run the migration:
       ./scripts/pg-control/migrate_sqlite_to_postgres.py           # all 3 orgs, Postgres
       ./scripts/pg-control/migrate_sqlite_to_postgres.py --org b2b # just one

## Setup (Doltgres path, Phase 5a)

1. Start Doltgres on a different port (5433 so it coexists with Postgres):
       ./scripts/pg-control/start_doltgres.sh

2. Set DOLTGRES_* env vars in .env (defaults in .env.example).

3. Run the migration with the doltgres target:
       ./scripts/pg-control/migrate_sqlite_to_postgres.py --target doltgres
       ./scripts/pg-control/migrate_sqlite_to_postgres.py --target doltgres --org b2b

## Output

Per-org databases (same names in both targets):
    crmarena_b2b       (from local_data/crmarenapro_b2b_data.db)
    crmarena_b2c       (from local_data/crmarenapro_b2c_data.db)
    crmarena_original  (from local_data/crmarena_data.db)

Each database contains lowercase table names mirroring the Salesforce
objects (account, case, casehistory__c, ..., voicecalltranscript__c)
with lowercase column names. Primary keys on `id`, indexes on common
foreign-key columns and date fields.
"""
import argparse
import os
import pathlib
import sys

# Self-bootstrap project root
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

import pandas as pd  # noqa: E402
from sqlalchemy import create_engine, text, String  # noqa: E402


# Source-to-destination mapping
ORG_TO_SQLITE = {
    "b2b":      "crmarenapro_b2b_data.db",
    "b2c":      "crmarenapro_b2c_data.db",
    "original": "crmarena_data.db",
}

ORG_TO_PG_DB = {
    "b2b":      "crmarena_b2b",
    "b2c":      "crmarena_b2c",
    "original": "crmarena_original",
}

# Common filter columns to index (lowercased Salesforce field names).
# Only indexed if the column exists in the target table.
INDEX_COLUMNS = [
    # Foreign keys
    "ownerid", "accountid", "contactid", "whatid", "whoid",
    "parentid", "caseid__c", "issueid__c", "orderitemid__c",
    "product2id", "opportunityid", "opportunityid__c",
    "quoteid", "orderid", "leadid", "leadid__c",
    "userid", "territory2id", "pricebook2id",
    # Common filter columns
    "createddate", "closeddate", "activitydate", "startdatetime",
    "status", "stagename", "field__c",
]


# Per-target env-var prefix + sensible defaults. All three targets speak the
# Postgres wire protocol so psycopg2 + SQLAlchemy work identically; only
# connection params differ (port so each container coexists on the same
# host, default user differs for CockroachDB which uses 'root' under
# --insecure mode).
TARGET_DEFAULTS = {
    "postgres":  {"prefix": "POSTGRES",  "port": "5432",  "user": "postgres"},
    "doltgres":  {"prefix": "DOLTGRES",  "port": "5433",  "user": "postgres"},
    "cockroach": {"prefix": "COCKROACH", "port": "26257", "user": "root"},
    # TiDB speaks the MySQL wire protocol (port 4000, user root, blank
    # password under the default insecure single-cluster setup). It uses the
    # mysql+pymysql SQLAlchemy dialect rather than the Postgres dialect.
    "tidb":      {"prefix": "TIDB",      "port": "4000",  "user": "root"},
}


def get_pg_url(dbname=None, target="postgres"):
    """Construct a Postgres-protocol SQLAlchemy URL from env vars.

    Reads {PREFIX}_USER / _PASSWORD / _HOST / _PORT env vars where PREFIX
    is determined by `target`. Defaults differ per target (see
    TARGET_DEFAULTS).

    For CockroachDB we use the dedicated `cockroachdb://` SQLAlchemy dialect
    (from the sqlalchemy-cockroachdb package). CockroachDB reports a version
    string like 'CockroachDB CCL v26.x.y...' which the stock Postgres
    dialect can't parse, breaking server-version lookup during connect.
    """
    cfg = TARGET_DEFAULTS[target]
    prefix = cfg["prefix"]
    default_host = "127.0.0.1" if target == "tidb" else "localhost"
    user = os.environ.get(f"{prefix}_USER", cfg["user"])
    pw   = os.environ.get(f"{prefix}_PASSWORD", "")
    host = os.environ.get(f"{prefix}_HOST", default_host)
    port = os.environ.get(f"{prefix}_PORT", cfg["port"])
    # Per-target admin db when none is specified: CockroachDB uses 'defaultdb'
    # (no 'postgres' db by default), TiDB uses the 'mysql' system db, others
    # use 'postgres'.
    if dbname is None:
        dbname = {"cockroach": "defaultdb", "tidb": "mysql"}.get(target, "postgres")
    if target == "cockroach":
        # cockroachdb dialect; sslmode=disable matches --insecure mode
        return f"cockroachdb://{user}:{pw}@{host}:{port}/{dbname}?sslmode=disable"
    if target == "tidb":
        # MySQL wire protocol via the pure-Python pymysql driver
        return f"mysql+pymysql://{user}:{pw}@{host}:{port}/{dbname}"
    return f"postgresql+psycopg2://{user}:{pw}@{host}:{port}/{dbname}"


def ensure_database(pg_dbname, target="postgres"):
    """CREATE DATABASE if it doesn't already exist (connecting to 'postgres' admin db).

    Works for both Postgres and Doltgres because Doltgres supports standard
    `CREATE DATABASE name` SQL (verified against the upstream README).
    """
    admin_db = "mysql" if target == "tidb" else "postgres"
    admin_engine = create_engine(get_pg_url(admin_db, target=target), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            # Identifier interpolation is safe here because pg_dbname is from
            # our hardcoded ORG_TO_PG_DB dict, not user input.
            if target == "tidb":
                # MySQL has no pg_database; CREATE DATABASE IF NOT EXISTS is
                # idempotent. Identifiers use backticks, not double quotes.
                conn.execute(text(f"CREATE DATABASE IF NOT EXISTS `{pg_dbname}`"))
                print(f"  ensured database '{pg_dbname}'")
            else:
                exists = conn.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :name"),
                    {"name": pg_dbname},
                ).fetchone()
                if exists:
                    print(f"  database '{pg_dbname}' already exists")
                else:
                    conn.execute(text(f'CREATE DATABASE "{pg_dbname}"'))
                    print(f"  created database '{pg_dbname}'")
    finally:
        admin_engine.dispose()


def list_sqlite_tables(src_engine):
    """Return the list of user tables in the SQLite source (excludes sqlite_* internals)."""
    with src_engine.connect() as conn:
        df = pd.read_sql_query(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name",
            conn,
        )
    return df["name"].tolist()


def migrate_table(orig_name, src_engine, dst_engine, target="postgres"):
    """Migrate one table from SQLite to Postgres/MySQL with lowercased identifiers."""
    pg_table = orig_name.lower()
    # Use SELECT * rather than read_sql_table to bypass SQLAlchemy's schema
    # reflection. SQLite uses "type affinity" (column types are advisory),
    # so columns declared as REAL can actually contain strings — e.g., the
    # Account.Phone column is declared REAL but holds values like
    # '000-111-2222'. read_sql_table would try to cast the string to float
    # based on the declared schema and crash. read_sql_query lets pandas
    # infer dtypes from the actual values, which always works.
    df = pd.read_sql_query(f'SELECT * FROM "{orig_name}"', src_engine)
    df.columns = [c.lower() for c in df.columns]
    n_rows, n_cols = df.shape
    # For TiDB/MySQL, force the 'id' column to VARCHAR(64). pandas maps Python
    # str -> SQLAlchemy TEXT -> MySQL TEXT, and MySQL TEXT columns cannot be a
    # PRIMARY KEY or be indexed without a key-length prefix. Salesforce ids are
    # <=18 chars, so VARCHAR(64) is safe and lets the id PK + index succeed.
    dtype = None
    if target == "tidb" and "id" in df.columns:
        dtype = {"id": String(64)}
    if n_rows == 0:
        # to_sql with method='multi' + chunksize on an empty df can be weird;
        # use the default insert (single statement) for empty tables.
        df.to_sql(pg_table, dst_engine, if_exists="replace", index=False, dtype=dtype)
    else:
        df.to_sql(
            pg_table, dst_engine,
            if_exists="replace", index=False,
            method="multi", chunksize=500, dtype=dtype,
        )
    return pg_table, n_rows, n_cols


def add_pk_and_indexes(dst_engine, tables, target="postgres"):
    """Add primary keys on 'id' and indexes on common filter columns.

    Quoting and the information_schema predicate differ by dialect:
      - Postgres/Doltgres/Cockroach: double-quoted identifiers, schema 'public'
      - TiDB/MySQL: backtick identifiers, schema = current database; no
        'CREATE INDEX IF NOT EXISTS' (plain CREATE INDEX, safe because
        if_exists='replace' just recreated the tables). Index attempts on
        TEXT columns fail (need a key-length prefix) and are skipped; the
        important 'id' index succeeds because id was forced to VARCHAR(64).
    """
    is_mysql = (target == "tidb")
    q = (lambda s: f"`{s}`") if is_mysql else (lambda s: f'"{s}"')
    schema_pred = "table_schema = DATABASE()" if is_mysql else "table_schema = 'public'"
    pk_added = 0
    idx_added = 0
    with dst_engine.connect() as conn:
        for orig_name in tables:
            pg_table = orig_name.lower()
            # Look up existing columns on this table
            cols_result = conn.execute(text(
                "SELECT column_name FROM information_schema.columns "
                f"WHERE table_name = :tname AND {schema_pred}"
            ), {"tname": pg_table}).fetchall()
            existing_cols = {row[0] for row in cols_result}

            # PK on id
            if "id" in existing_cols:
                try:
                    conn.execute(text(
                        f'ALTER TABLE {q(pg_table)} ADD PRIMARY KEY (id)'
                    ))
                    pk_added += 1
                except Exception:
                    pass  # likely duplicate ids or already constrained

            # Indexes on common filter columns
            for col in INDEX_COLUMNS:
                if col in existing_cols:
                    idx_name = f"idx_{pg_table}_{col}"
                    if is_mysql:
                        create_idx = f'CREATE INDEX {q(idx_name)} ON {q(pg_table)} ({q(col)})'
                    else:
                        create_idx = (f'CREATE INDEX IF NOT EXISTS {q(idx_name)} '
                                      f'ON {q(pg_table)} ({q(col)})')
                    try:
                        conn.execute(text(create_idx))
                        idx_added += 1
                    except Exception:
                        pass
        conn.commit()
    return pk_added, idx_added


def migrate_one_org(org, local_data, target="postgres"):
    """Migrate one org's SQLite file into its Postgres-protocol database."""
    sqlite_file = ORG_TO_SQLITE[org]
    pg_dbname   = ORG_TO_PG_DB[org]
    sqlite_path = local_data / sqlite_file

    if not sqlite_path.exists():
        print(f"\n=== {org} ===")
        print(f"  skipping: {sqlite_path} not found")
        return

    print(f"\n=== {org}: {sqlite_path.name} -> {target}:{pg_dbname} ===")
    ensure_database(pg_dbname, target=target)

    src = create_engine(f"sqlite:///{sqlite_path.resolve()}")
    dst = create_engine(get_pg_url(pg_dbname, target=target))

    try:
        tables = list_sqlite_tables(src)
        print(f"  found {len(tables)} tables")

        total_rows = 0
        for orig_name in tables:
            pg_table, n_rows, n_cols = migrate_table(orig_name, src, dst, target=target)
            print(f"    {orig_name:<28} -> {pg_table:<28}  rows={n_rows:>5}  cols={n_cols:>3}")
            total_rows += n_rows
        print(f"  total: {total_rows} rows across {len(tables)} tables")

        pk_added, idx_added = add_pk_and_indexes(dst, tables, target=target)
        print(f"  added {pk_added} primary keys, {idx_added} indexes")

        # Doltgres only: stage all changes and commit them to the current
        # branch (usually 'main'). Without this, the data lives only in the
        # working set; branches created from main would inherit an empty
        # state (confirmed by scripts/pg-control/probe_doltgres_branching.py).
        # Use a fresh AUTOCOMMIT engine so the dolt_commit doesn't get tangled
        # with any open transaction on the migration engine.
        if target == "doltgres":
            commit_engine = create_engine(
                get_pg_url(pg_dbname, target=target),
                isolation_level="AUTOCOMMIT",
            )
            try:
                with commit_engine.connect() as conn:
                    conn.execute(text("SELECT dolt_add('-A')"))
                    conn.execute(text(
                        f"SELECT dolt_commit('-m', 'Initial migration of {org} org')"
                    ))
                print(f"  committed migrated data to current branch (Doltgres)")
            finally:
                commit_engine.dispose()
    finally:
        src.dispose()
        dst.dispose()


def verify_postgres_connection(target="postgres"):
    """Fail fast if we can't reach the target Postgres-protocol server."""
    cfg = TARGET_DEFAULTS[target]
    prefix = cfg["prefix"]
    admin_db = "mysql" if target == "tidb" else "postgres"
    url = get_pg_url(admin_db, target=target)
    # Redact password for the log
    default_host = "127.0.0.1" if target == "tidb" else "localhost"
    user = os.environ.get(f"{prefix}_USER", cfg["user"])
    host = os.environ.get(f"{prefix}_HOST", default_host)
    port = os.environ.get(f"{prefix}_PORT", cfg["port"])
    scheme = "mysql" if target == "tidb" else "postgresql"
    safe_url = f"{scheme}://{user}:***@{host}:{port}/{admin_db}"
    print(f"Connecting to {target} at {safe_url} ...", end=" ", flush=True)
    try:
        admin = create_engine(url)
        with admin.connect():
            pass
        admin.dispose()
        print("OK")
    except Exception as e:
        print(f"\n\nFAILED to connect: {e}", file=sys.stderr)
        print("\nCheck that:", file=sys.stderr)
        if target == "postgres":
            print("  - Postgres is running (e.g., docker ps | grep postgres)", file=sys.stderr)
            print("  - POSTGRES_HOST, POSTGRES_PORT, POSTGRES_USER, POSTGRES_PASSWORD "
                  "are set in .env", file=sys.stderr)
        elif target == "doltgres":
            print("  - Doltgres is running (e.g., docker ps | grep doltgres)", file=sys.stderr)
            print("    Start with: ./scripts/pg-control/start_doltgres.sh", file=sys.stderr)
            print("  - DOLTGRES_HOST, DOLTGRES_PORT, DOLTGRES_USER, DOLTGRES_PASSWORD "
                  "are set in .env", file=sys.stderr)
        elif target == "tidb":
            print("  - TiDB is running (e.g., docker ps | grep crmarena-tidb)", file=sys.stderr)
            print("    Start with: ./scripts/pg-control/start_tidb.sh", file=sys.stderr)
            print("  - TIDB_HOST, TIDB_PORT, TIDB_USER are set in .env "
                  "(TIDB_PASSWORD blank for the default insecure setup)", file=sys.stderr)
            print("  - pymysql is installed in the venv (.venv/bin/pip install pymysql)",
                  file=sys.stderr)
        else:  # cockroach
            print("  - CockroachDB is running (e.g., docker ps | grep cockroach)", file=sys.stderr)
            print("    Start with: ./scripts/pg-control/start_cockroach.sh", file=sys.stderr)
            print("  - COCKROACH_HOST, COCKROACH_PORT, COCKROACH_USER are set in "
                  ".env (COCKROACH_PASSWORD blank for --insecure mode)", file=sys.stderr)
        print("  - psycopg2-binary and SQLAlchemy are installed in the venv "
              "(.venv/bin/pip install psycopg2-binary SQLAlchemy)", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--org",
        choices=list(ORG_TO_SQLITE.keys()) + ["all"],
        default="all",
        help="Which org's data to migrate (default: all)",
    )
    parser.add_argument(
        "--local-data",
        default="local_data",
        help="Directory containing SQLite files (default: %(default)s)",
    )
    parser.add_argument(
        "--target",
        choices=["postgres", "doltgres", "cockroach", "tidb"],
        default="postgres",
        help=(
            "Destination DB. 'postgres' (default) reads POSTGRES_* env vars; "
            "'doltgres' reads DOLTGRES_* env vars; 'cockroach' reads "
            "COCKROACH_* env vars; 'tidb' reads TIDB_* env vars. The first "
            "three speak the Postgres wire protocol; 'tidb' speaks MySQL "
            "(mysql+pymysql dialect, backtick quoting, MySQL information_schema)."
        ),
    )
    args = parser.parse_args()

    verify_postgres_connection(target=args.target)

    orgs = [args.org] if args.org != "all" else list(ORG_TO_SQLITE.keys())
    local_data = pathlib.Path(args.local_data)

    for org in orgs:
        migrate_one_org(org, local_data, target=args.target)

    print(f"\nAll migrations done (target={args.target}).")


if __name__ == "__main__":
    main()
