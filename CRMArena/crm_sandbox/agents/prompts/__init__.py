"""Backward-compatible re-exports for the prompts package.

This file exists so that:

    from crm_sandbox.agents.prompts import REACT_INTERNAL_PROMPT
    from crm_sandbox.agents.prompts import SCHEMA_STRING
    # ... etc.

continues to work after the move from prompts.py (single module file)
to prompts/ (package directory containing one module per backend).

The Salesforce constants are re-pulled into the package's top-level
namespace via `from .salesforce import *`, preserving the original
module's public surface bit-identically. No importing code (chat_agent.py,
tool_call_agent.py, future scripts) needs to be modified for this
Phase 0 relocation.

Future phases will add backend-specific modules (postgres.py, doltgres.py)
alongside salesforce.py. At that point this __init__.py will also do:

    from . import salesforce
    from . import postgres
    # ...

so that callers performing backend dispatch can write
`prompts.postgres.REACT_INTERNAL_PROMPT`.
"""
from .salesforce import *  # noqa: F401, F403

# Phase 3 of BACKEND_MIGRATION_PLAN: also expose submodules so the backend
# dispatch in chat_agent.py can write `prompts.salesforce.REACT_INTERNAL_PROMPT`
# vs `prompts.postgres.REACT_INTERNAL_PROMPT` at runtime.
from . import salesforce  # noqa: F401
from . import postgres    # noqa: F401
from . import doltgres    # noqa: F401
from . import cockroach   # noqa: F401
