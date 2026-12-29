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

    if not isinstance(w.db, PostgreSQLBinding) or w.step is not None:
        raise ValueError("Neon requires PostgreSQL without durable steps")

    if not main.host or "-pooler" in main.host or w.config.engine_kwargs:
        raise ValueError("Use a direct Neon URL and default engine settings")

    parent = os.environ["NEON_PARENT_ID"]
    api = (
        "https://console.neon.tech/api/v2/projects/"
        f"{w.config.neon_project_id}/branches"
    )
    headers = {
        "Authorization": "Bearer " + os.environ["NEON_API_KEY"]
    }

    def request(method, suffix="", **kwargs):
        for attempt in range(6):
            r = httpx.request(
                method, api + suffix,
                headers=headers, timeout=20, **kwargs
            )
            if r.status_code not in (423, 503) or attempt == 5:
                r.raise_for_status()
                return r
            time.sleep(0.25 * 2**attempt)

    # Create branch from main.
    w.check_deadline()

    data = request("POST", json={
        "branch": {
            "parent_id": parent,
            "name": "dory-" + uuid4().hex,
        },
        "endpoints": [{"type": "read_write"}],
    }).json()

    bid = data["branch"]["id"]

    if not bid or bid == parent:
        raise RuntimeError("Invalid child branch ID")

    try:
        ep = data["endpoints"][0]
        host = ep["host"]

        if ep["branch_id"] != bid or not host or host == main.host:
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
        # Discard the private workspace.
        request("DELETE", "/" + bid)