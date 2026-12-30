import os
import random
import time
from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4

import sqlalchemy as sa

from ._postgresql import PostgreSQLBinding


@contextmanager
def workspace(w):
    from databricks.sdk import WorkspaceClient
    from databricks.sdk.common.lro import LroOptions
    from databricks.sdk.errors import NotFound
    from databricks.sdk.service.postgres import Branch, BranchSpec, Duration
    from .once import _Execution

    owner = getattr(w.step, "__self__", None)
    plain_once = (
        isinstance(owner, _Execution)
        and w.step == owner.step
        and owner._step is None
    )
    if not isinstance(w.db, PostgreSQLBinding) or (w.step is not None and not plain_once):
        raise ValueError("Lakebase requires PostgreSQL without durable steps")

    main = w.db.engine.url
    if not main.host or "-pooler" in main.host or w.config.engine_kwargs:
        raise ValueError("Use a direct Lakebase URL and default engine settings")

    pg = WorkspaceClient().postgres
    project = f"projects/{w.config.neon_project_id}"
    source = f"{project}/branches/{os.environ['LAKEBASE_PARENT_ID']}"

    if not any(e.status.hosts.host == main.host for e in pg.list_endpoints(parent=source)):
        raise ValueError("Parent endpoint mismatch")

    bid = "dory-" + uuid4().hex[:16]
    child_name = f"{project}/branches/{bid}"
    spec = BranchSpec(source_branch=source, ttl=Duration(seconds=3600))

    # Retry transient Lakebase errors with exponential backoff.
    def retry(label, fn, attempts):
        cleanup = label == "delete"
        end = time.monotonic() + 10 if cleanup else w.ends_at

        for i in range(attempts):
            if not cleanup:
                w.check_deadline()
            try:
                return fn()
            except Exception as exc:
                msg = str(exc).lower()
                busy = "too many operations in progress" in msg

                if label == "connect" and isinstance(exc, sa.exc.OperationalError):
                    busy = any(x in msg for x in (
                        "concurrently active endpoints", "starting up",
                        "connection refused", "timeout expired", "not yet ready",
                    ))

                if not busy or i + 1 == attempts:
                    raise

                cap = min(2.0, 0.2 * 2**i)
                delay = min(end - time.monotonic(), random.uniform(cap / 2, cap))

                if delay <= 0:
                    if not cleanup:
                        w.check_deadline()
                    raise

                print(f"[Lakebase] Retry {label} {bid} {i+1} {delay:.2f}s", flush=True)
                time.sleep(delay)

                if cleanup and time.monotonic() >= end:
                    raise

    def create():
        return pg.create_branch(parent=project, branch_id=bid, branch=Branch(spec=spec))

    def delete():
        try:
            return pg.delete_branch(name=child_name)
        except NotFound:
            return None

    # Create branch from production.
    print(f"[Lakebase] Creating {child_name}", flush=True)
    start = time.monotonic()
    op = retry("create", create, 10)
    finished = False

    try:
        left = max(0, w.ends_at - time.monotonic())
        op.wait(LroOptions(timeout=timedelta(seconds=left)))

        print(f"[Lakebase] Created in {time.monotonic()-start:.3f}s", flush=True)

        ep, = pg.list_endpoints(parent=child_name)
        host = ep.status.hosts.host

        if not host or host == main.host:
            raise RuntimeError("Invalid child endpoint")

        # Reuse the existing PostgreSQL binding.
        class Child(PostgreSQLBinding):
            def _engine(self, url, kwargs):
                tls = url.query.get("sslmode", "require")
                if tls not in ("require", "verify-ca", "verify-full"):
                    raise ValueError("Lakebase requires TLS")

                child = url.set(host=host, query={"sslmode": tls})
                return super()._engine(child, kwargs)

        db = Child(w.config, w.canon)
        env = {}

        def connect():
            with db.engine.connect() as conn:
                conn.exec_driver_sql("SELECT 1")

        # Execute SQL on the private branch.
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
            retry("connect", connect, 100)
            w.check_deadline()
            yield execute
        finally:
            db.dispose()

        finished = True

    finally:
        # Discard the private branch.
        print(f"[Lakebase] Deleting {child_name}", flush=True)
        start = time.monotonic()

        try:
            op = retry("delete", delete, 8)

            if op is not None:
                left = max(0, start + 10 - time.monotonic())
                op.wait(LroOptions(timeout=timedelta(seconds=left)))

            print(f"[Lakebase] Deleted in {time.monotonic()-start:.3f}s", flush=True)

        except Exception as exc:
            print(f"[Lakebase] Cleanup failed {child_name} {type(exc).__name__}", flush=True)

            if finished:
                raise