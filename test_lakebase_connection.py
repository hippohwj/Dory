import os

import sqlalchemy as sa

from dotenv import load_dotenv
from databricks.sdk import WorkspaceClient


load_dotenv(".env")


# =====================================
# 1. Check environment
# =====================================

keys = [
    "DATABRICKS_HOST",
    "DATABRICKS_TOKEN",
    "NEON_PROJECT_ID",
    "LAKEBASE_PARENT_ID",
    "NEON_DATABASE_URL",
]

for key in keys:
    if not os.environ.get(key):
        raise RuntimeError(f"Missing {key}")

print("[OK] Environment variables")


# =====================================
# 2. Check Databricks API
# =====================================

client = WorkspaceClient()

project = (
    f"projects/{os.environ['NEON_PROJECT_ID']}"
)

parent = (
    f"{project}/branches/"
    f"{os.environ['LAKEBASE_PARENT_ID']}"
)

print("Project:", project)
print("Parent:", parent)

branch = client.postgres.get_branch(
    name=parent
)

print("[OK] Branch:", branch.name)


# =====================================
# 3. Check endpoint
# =====================================

endpoints = list(
    client.postgres.list_endpoints(
        parent=parent
    )
)

url = sa.make_url(
    os.environ["NEON_DATABASE_URL"]
)

hosts = [
    ep.status.hosts.host
    for ep in endpoints
]

if url.host not in hosts:
    raise RuntimeError(
        "Database URL does not match parent branch"
    )

print("[OK] Parent endpoint")


# =====================================
# 4. Check PostgreSQL
# =====================================

engine = sa.create_engine(
    url,
    connect_args={"connect_timeout": 15},
    isolation_level="SERIALIZABLE",
)

try:
    with engine.connect() as conn:

        print(
            "Database:",
            conn.scalar(sa.text("SELECT current_database()"))
        )

        print(
            "User:",
            conn.scalar(sa.text("SELECT current_user"))
        )

        isolation = conn.scalar(
            sa.text("SHOW transaction_isolation")
        )

        print("Isolation:", isolation)

        assert isolation == "serializable"

        result = conn.scalar(
            sa.text("SELECT 42")
        )

        assert result == 42

        print("[OK] PostgreSQL")

finally:
    engine.dispose()


print("\nALL CONNECTION TESTS PASSED!")
