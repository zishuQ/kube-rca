from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from sqlalchemy.sql.elements import TextClause


class Database:
    """SQLAlchemy 2 async access to the application PostgreSQL database."""

    def __init__(self, url: str) -> None:
        if not url.startswith(("postgresql+psycopg://", "postgresql://")):
            raise ValueError("CLOUD_DIAG_DATABASE_URL must be a PostgreSQL URL")
        sqlalchemy_url = url.replace("postgresql://", "postgresql+psycopg://", 1)
        self.url = sqlalchemy_url
        self.engine: AsyncEngine = create_async_engine(
            sqlalchemy_url,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
        )

    async def close(self) -> None:
        await self.engine.dispose()

    async def ping(self) -> bool:
        row = await self.fetch_one("SELECT 1 AS ok")
        return bool(row and row["ok"] == 1)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncConnection]:
        async with self.engine.begin() as connection:
            yield connection

    async def fetch_one(
        self,
        query: str,
        params: Mapping[str, Any] | None = None,
        *,
        expanding: Sequence[str] = (),
        connection: AsyncConnection | None = None,
    ) -> RowMapping | None:
        if connection is not None:
            result = await connection.execute(self._statement(query, expanding), dict(params or {}))
            return result.mappings().first()
        async with self.engine.connect() as connection:
            statement = self._statement(query, expanding)
            result = await connection.execute(statement, dict(params or {}))
            return result.mappings().first()

    async def fetch_all(
        self,
        query: str,
        params: Mapping[str, Any] | None = None,
        *,
        expanding: Sequence[str] = (),
        connection: AsyncConnection | None = None,
    ) -> list[RowMapping]:
        if connection is not None:
            result = await connection.execute(self._statement(query, expanding), dict(params or {}))
            return list(result.mappings().all())
        async with self.engine.connect() as connection:
            statement = self._statement(query, expanding)
            result = await connection.execute(statement, dict(params or {}))
            return list(result.mappings().all())

    async def execute(
        self,
        query: str,
        params: Mapping[str, Any] | None = None,
        *,
        connection: AsyncConnection | None = None,
    ) -> None:
        statement = text(query)
        if connection is not None:
            await connection.execute(statement, dict(params or {}))
            return
        async with self.engine.begin() as owned_connection:
            await owned_connection.execute(statement, dict(params or {}))

    async def execute_many(
        self,
        query: str,
        params: Sequence[Mapping[str, Any]],
        *,
        connection: AsyncConnection | None = None,
    ) -> None:
        statement = text(query)
        values = [dict(item) for item in params]
        if not values:
            return
        if connection is not None:
            await connection.execute(statement, values)
            return
        async with self.engine.begin() as owned_connection:
            await owned_connection.execute(statement, values)

    @staticmethod
    def _statement(query: str, expanding: Sequence[str]) -> TextClause:
        statement = text(query)
        for name in expanding:
            statement = statement.bindparams(bindparam(name, expanding=True))
        return statement
