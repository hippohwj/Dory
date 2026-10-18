"""AoD: speculative agent transactions on PostgreSQL.

The core depends on no framework; a framework attaches through AgentBridge.
On DBOS (aod.dbos, the `dbos` extra):

    aod = DbosAoD(datasource=SQLAlchemyDatasource.create(DSN),
                  dbos_client=DBOSClient(system_database_url=SYS_DB),
                  tenant_id="shop")

    @aod.transaction()                   # db task, written with aod.sql_session()
    @aod.compute(version="review-v1")    # compute task (model call)
    @aod.workflow()                      # AoD transaction = one DBOS workflow

In LangGraph (aod.langgraph, the `langgraph` extra), LangGraphAoD with the
same decorators; a node calls the @aod.workflow() function.

Without a framework, the same task decorators and:

    aod = AoD(engine=create_engine(DSN), tenant_id="shop")
    aod.run("refund-0001", refund_agent, ("c-17", "o-42"))

The business database is an SQLAlchemy engine (db tasks use aod.sql_session())
or, with the `postgres` extra, a psycopg conninfo (db tasks use aod.cursor()):

    aod = AoD(conninfo="postgresql://shop@db/shop", tenant_id="shop")
"""

from ._api import AoD
from ._bridge import AgentBridge, PlainBridge
from ._codec import Codec, Projector
from ._config import AodConfig
from ._errors import AodError, CanonicalError, Reason, TaskError
from ._ids import stable_id
from ._memo import MemoStore
from ._requests import RequestManager
from ._types import RetryPolicy

__all__ = [
    "AgentBridge",
    "AoD",
    "AodConfig",
    "AodError",
    "CanonicalError",
    "Codec",
    "MemoStore",
    "PlainBridge",
    "Projector",
    "Reason",
    "RequestManager",
    "RetryPolicy",
    "TaskError",
    "stable_id",
]
