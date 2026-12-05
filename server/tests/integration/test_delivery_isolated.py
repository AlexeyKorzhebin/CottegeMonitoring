"""Opt-in PostgreSQL check; creates and removes its own isolated schema.

COTTAGE_DELIVERY_TEST_DB_URL must identify a DB where test schemas may be created.
No existing tables or services are modified.
"""

import os
import uuid
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cottage_monitoring.models import Base
from cottage_monitoring.models.delivery import DeliveryReceipt
from cottage_monitoring.models.event import Event
from cottage_monitoring.models.house import House
from cottage_monitoring.models.state import CurrentState
from cottage_monitoring.services import delivery_service as svc


@pytest.mark.integration
@pytest.mark.asyncio
async def test_committed_replay_restart_dedupe_and_latest_state(monkeypatch):
    url = os.getenv("COTTAGE_DELIVERY_TEST_DB_URL")
    if not url:
        pytest.skip("Set COTTAGE_DELIVERY_TEST_DB_URL for isolated PostgreSQL check")
    schema = "test_delivery_" + uuid.uuid4().hex
    admin = create_async_engine(url)
    async with admin.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as session:
            session.add(House(house_id="test"))
            await session.commit()
        monkeypatch.setattr(svc, "async_session_factory", factory)
        monkeypatch.setattr(svc, "_write_redis", AsyncMock())
        from cottage_monitoring import deps

        publish = AsyncMock()
        monkeypatch.setattr(deps.mqtt_client, "publish", publish)
        newer = {"event_id": "1", "seq": 1, "ts": 1700000010, "ga": "1/2/3", "value": 20}
        older = {**newer, "event_id": "2", "ts": 1700000000, "value": 10}
        payload = {"stream_id": "journal-a", "batch_id": "new", "events": [newer]}
        unavailable = create_async_engine(
            "postgresql+asyncpg://test:test@127.0.0.1:1/unavailable",
            connect_args={"timeout": 1},
        )
        monkeypatch.setattr(svc, "async_session_factory", async_sessionmaker(unavailable))
        try:
            with pytest.raises(OSError):
                await svc.handle_history_batch("test", "lm", payload, "ack")
            publish.assert_not_awaited()
        finally:
            await unavailable.dispose()
        monkeypatch.setattr(svc, "async_session_factory", factory)
        with pytest.raises(ValueError, match="history gap"):
            await svc.handle_history_batch("test", "lm", {**payload, "events": [older]}, "ack")
        publish.assert_not_awaited()
        await svc.handle_history_batch("test", "lm", payload, "ack")
        # Lost ACK/restarted process and a regrouped batch retain event identity.
        await svc.handle_history_batch("test", "lm", {**payload, "batch_id": "retry"}, "ack")
        await svc.handle_history_batch(
            "test", "lm", {**payload, "batch_id": "old", "events": [older]}, "ack"
        )
        # A restarted client's legacy seq may repeat with the same timestamp.
        restarted = {**newer, "event_id": "3", "value": 30}
        await svc.handle_history_batch(
            "test", "lm", {**payload, "batch_id": "restart", "events": [restarted]}, "ack"
        )
        async with factory() as session:
            assert await session.scalar(select(func.count()).select_from(Event)) == 3
            assert await session.scalar(select(func.count()).select_from(DeliveryReceipt)) == 1
            state = await session.scalar(select(CurrentState))
            assert state.value == 30
            assert state.ts.timestamp() == newer["ts"]
        # Recreated/lost spool gets a new stream; numeric IDs can restart safely.
        fresh = {**newer, "ts": 1700000020, "value": 40}
        await svc.handle_history_batch(
            "test",
            "lm",
            {
                "stream_id": "journal-b",
                "batch_id": "new",
                "events": [fresh],
            },
            "ack",
        )
        async with factory() as session:
            assert await session.scalar(select(func.count()).select_from(Event)) == 4
            assert await session.scalar(select(func.count()).select_from(DeliveryReceipt)) == 2
            state = await session.scalar(select(CurrentState))
            assert state.value == 40
        assert publish.await_count == 5
    finally:
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redis_cache_does_not_regress_after_commit_reordering():
    url = os.getenv("COTTAGE_DELIVERY_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set COTTAGE_DELIVERY_TEST_REDIS_URL for isolated Redis check")
    from cottage_monitoring.services.redis_cache import RedisCache

    cache = RedisCache(url)
    await cache.connect()
    house = "test-delivery-" + uuid.uuid4().hex
    try:
        base = {"ts": 20, "value": 2, "server_received_ts": "2026-12-05T12:00:02+00:00"}
        await cache.set_state(house, "1-2-3", base)
        await cache.set_state(house, "1-2-3", {**base, "ts": 10, "value": 1})
        assert await cache.get_state(house, "1-2-3") == base
        await cache.set_state(
            house,
            "1-2-3",
            {
                **base,
                "value": 0,
                "server_received_ts": "2026-12-05T12:00:01+00:00",
            },
        )
        assert await cache.get_state(house, "1-2-3") == base
    finally:
        await cache._client.delete(cache._key(house))
        await cache.disconnect()
