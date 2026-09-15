"""SQL prompt templates for the Doltgres backend.

Doltgres speaks the Postgres wire protocol and uses Postgres-compatible
SQL syntax for every construct the agent exercises in the existing
benchmark tasks (SELECT, JOIN, WHERE, ILIKE, GROUP BY, HAVING,
ORDER BY, LIMIT, aggregates). For Phase 5b the agent-facing prompts are
therefore identical to the Postgres ones.

Implementation: this module re-exports prompts.postgres so chat_agent's
backend dispatch resolves `_prompts.doltgres.REACT_INTERNAL_PROMPT` to
the same content as `_prompts.postgres.REACT_INTERNAL_PROMPT`. Zero
duplication.

When Phase 5c (or later) wants to introduce Dolt-specific branching
guidance for the agent (e.g., examples using dolt_branch / dolt_checkout
/ dolt_merge / dolt.log / dolt.diff_<table>), override individual
constants below the wildcard import:

    from crm_sandbox.agents.prompts.postgres import *  # noqa: F401, F403

    REACT_INTERNAL_PROMPT = '''\\
    ...new content mentioning dolt_*() branching functions...
    '''

For now we keep it pure re-export.
"""
from crm_sandbox.agents.prompts.postgres import *  # noqa: F401, F403
