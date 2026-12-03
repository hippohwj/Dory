from typing import Any, Dict

import sqlalchemy as sa

from dbos._datasource import SQLAlchemyDatasource


class MySqlSyncDatasource(SQLAlchemyDatasource):
    def _create_engine(
        self,
        database_url: str,
        engine_kwargs: Dict[str, Any],
    ) -> sa.Engine:

        return sa.create_engine(
            database_url,
            **engine_kwargs,
        )

    def run_migrations(self) -> None:

        return

    def verify_migrations(self) -> None:
        return

    def _is_serialization_error(
        self,
        error: Exception,
    ) -> bool:
        return False