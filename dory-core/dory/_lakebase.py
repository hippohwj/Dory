import os
import time
from contextlib import contextmanager
from uuid import uuid4

import httpx
import sqlalchemy as sa

from ._postgresql import PostgreSQLBinding


@contextmanager
def workspace(w):
    main = w.db.engine.url

    from .once import _Execution

    owner = getattr(w.step, "__self__", None)

    plain_once = (
        isinstance(owner, _Execution)
        and w.step == owner.step
        and owner._step is None
    )

    if not isinstance(w.db, PostgreSQLBinding) or (
        w.step is not None and not plain_once
    ):
        raise ValueError(
            "Lakebase requires PostgreSQL without durable steps"
        )

    if not main.host or "-pooler" in main.host or w.config.engine_kwargs:
        raise ValueError("Use a direct Neon URL and default engine settings")

    from databricks.sdk import WorkspaceClient
    from databricks.sdk.service.postgres import (
        Branch,
        BranchSpec,
        Duration,
    )

    pg = WorkspaceClient().postgres

    project = f"projects/{w.config.neon_project_id}"

    source = (
        f"{project}/branches/"
        f"{os.environ['LAKEBASE_PARENT_ID']}"
    )

    if not any(
        e.status.hosts.host == main.host
        for e in pg.list_endpoints(parent=source)
    ):
        raise ValueError("Parent endpoint mismatch")

    w.check_deadline()

    bid = "dory-" + uuid4().hex[:16]

    child_name = f"{project}/branches/{bid}"

    spec = BranchSpec(
        source_branch=source,
        ttl=Duration(seconds=3600),
    )

    print(f"[Lakebase] Creating {child_name}", flush=True)

    start = time.perf_counter()

    pg.create_branch(
        parent=project,
        branch_id=bid,
        branch=Branch(spec=spec),
    ).wait()

    print(
        f"[Lakebase] Created in {time.perf_counter()-start:.3f}s",
        flush=True,
    )

    try:
        ep, = pg.list_endpoints(parent=child_name)

        host = ep.status.hosts.host

        if not host or host == main.host:
            raise RuntimeError("Invalid child endpoint")

        # Reuse the existing PostgreSQL binding.
        class Child(PostgreSQLBinding):
            def _engine(self, url, kwargs):
                tls = url.query.get("sslmode", "require")
                if tls not in ("require", "verify-ca", "verify-full"):
                    raise ValueError("Neon requires TLS")

                child = url.set(host=host, query={"sslmode": tls})
                return super()._engine(child, kwargs)

        db = Child(w.config, w.canon)
        env = {}

        def execute(call):
            nonlocal env

            w.check_deadline()
            tx = db.begin(private=True)

            try:
                tx.env.update(env)
                result = db.run_in_savepoint(tx, call)
                pending = tx.env.copy()

                db.commit(tx)

                env = pending
                return result
            finally:
                db.rollback(tx)

        try:
            # Wait until the branch accepts connections.
            for i in range(15):
                w.check_deadline()
                try:
                    with db.engine.connect() as c:
                        c.exec_driver_sql("SELECT 1")
                    break
                except sa.exc.OperationalError:
                    if i == 14:
                        raise
                    time.sleep(0.5)

            yield execute
        finally:
            db.dispose()

    finally:
        print(f"[Lakebase] Deleting {child_name}", flush=True)

        start = time.perf_counter()

        pg.delete_branch(name=child_name).wait()

        print(
            f"[Lakebase] Deleted in {time.perf_counter()-start:.3f}s",
            flush=True,
        )