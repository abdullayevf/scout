import asyncio
from collections.abc import Mapping
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, DefaultKeyBuilder, StateType, StorageKey
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from apps.shared.db import session_scope
from apps.shared.models import FsmState

_keys = DefaultKeyBuilder()


class PostgresStorage(BaseStorage):
    """aiogram dialog state in Postgres, so any serverless instance can resume a chat."""

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        value = state.state if isinstance(state, State) else state
        await asyncio.to_thread(_write, key, {"state": value})

    async def get_state(self, key: StorageKey) -> str | None:
        row = await asyncio.to_thread(_read, key)
        return row.state if row else None

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        await asyncio.to_thread(_write, key, {"data": dict(data)})

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        row = await asyncio.to_thread(_read, key)
        return dict(row.data) if row else {}

    async def close(self) -> None:
        pass


def _read(key: StorageKey) -> FsmState | None:
    with session_scope() as s:
        return s.get(FsmState, _keys.build(key))


def _write(key: StorageKey, values: dict[str, Any]) -> None:
    stmt = insert(FsmState).values(key=_keys.build(key), **{"data": {}, **values})
    with session_scope() as s:
        s.execute(
            stmt.on_conflict_do_update(
                index_elements=[FsmState.key], set_={**values, "updated_at": func.now()}
            )
        )
