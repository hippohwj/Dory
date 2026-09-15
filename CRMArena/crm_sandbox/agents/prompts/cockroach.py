"""CockroachDB prompts: re-export from postgres.

CockroachDB speaks the Postgres wire protocol and accepts standard SQL,
so the same prompts work. Kept as a separate module so future divergence
(e.g., adding CockroachDB-specific hints about MVCC or AS OF SYSTEM TIME)
is possible without touching the Postgres prompts.
"""
from crm_sandbox.agents.prompts.postgres import *  # noqa: F401, F403
