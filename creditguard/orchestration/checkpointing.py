"""LangGraph checkpointers for the case workflow.

CHECKPOINTER:
  * ``memory``: InMemorySaver. Tests and demos; lost on restart.
  * ``sqlite``: AsyncSqliteSaver (langgraph-checkpoint-sqlite), file CHECKPOINT_PATH. Development; survives restarts.
  * ``postgres``: AsyncPostgresSaver (langgraph-checkpoint-postgres), CHECKPOINT_DATABASE_URL. Production target.

The graph state holds only JSON-compatible values, which the checkpoint serialisers accept without pickling.
"""
from __future__ import annotations

from contextlib import asynccontextmanager


@asynccontextmanager
async def open_checkpointer(settings):
    kind = settings.checkpointer
    if kind == "memory":
        from langgraph.checkpoint.memory import InMemorySaver

        yield InMemorySaver()
    elif kind == "sqlite":
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        async with AsyncSqliteSaver.from_conn_string(settings.checkpoint_path) as saver:
            yield saver
    elif kind == "postgres":
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        if not settings.checkpoint_database_url:
            raise RuntimeError("CHECKPOINTER=postgres needs CHECKPOINT_DATABASE_URL")
        async with AsyncPostgresSaver.from_conn_string(settings.checkpoint_database_url) as saver:
            await saver.setup()  # creates the checkpoint tables on first use
            yield saver
    else:
        raise RuntimeError(f"CHECKPOINTER must be memory, sqlite or postgres, got {kind!r}")
