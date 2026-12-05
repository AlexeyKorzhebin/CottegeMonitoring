"""Application ACK only after atomic telemetry + identity + current-state commit."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from cottage_monitoring.db.session import async_session_factory
from cottage_monitoring.models.delivery import DeliveryReceipt
from cottage_monitoring.models.state import CurrentState
from cottage_monitoring.services.event_service import handle_event
from cottage_monitoring.services.state_service import _write_redis, storage_ga


def validate_batch(payload: dict) -> list[dict]:
    stream_id = payload.get("stream_id")
    if not isinstance(stream_id, str) or not 1 <= len(stream_id) <= 128:
        raise ValueError("invalid stream_id")
    batch_id = payload.get("batch_id")
    events = payload.get("events")
    if not isinstance(batch_id, str) or not 1 <= len(batch_id) <= 256:
        raise ValueError("invalid batch_id")
    if not isinstance(events, list) or not 1 <= len(events) <= 1000:
        raise ValueError("invalid history events")
    previous_id = 0
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("invalid history event")
        identity = event.get("event_id")
        ts = event.get("ts")
        if (
            not isinstance(identity, str)
            or len(identity) > 19
            or not identity.isascii()
            or not identity.isdecimal()
            or not 0 < int(identity) < 2**63
        ):
            raise ValueError("invalid event_id")
        if int(identity) <= previous_id:
            raise ValueError("history events must have strictly increasing event_id")
        previous_id = int(identity)
        if isinstance(ts, bool) or not isinstance(ts, (int, float)) or not math.isfinite(ts):
            raise ValueError("invalid event timestamp")
        try:
            datetime.fromtimestamp(ts, tz=UTC)
        except (ValueError, OverflowError, OSError) as exc:
            raise ValueError("invalid event timestamp") from exc
        ga = event.get("ga")
        if ga is not None and (not isinstance(ga, str) or not 1 <= len(storage_ga(ga)) <= 16):
            raise ValueError("invalid event ga")
    return events


def undelivered_contiguous(events: list[dict], highwater: int) -> list[dict]:
    pending = [event for event in events if int(event["event_id"]) > highwater]
    expected = highwater + 1
    for event in pending:
        if int(event["event_id"]) != expected:
            raise ValueError("history gap: deliver missing event_id before this batch")
        expected += 1
    return pending


async def handle_history_batch(
    house_id: str, device_id: str, payload: dict, ack_topic: str
) -> None:
    events = validate_batch(payload)
    affected = {storage_ga(e["ga"]) for e in events if e.get("ga") is not None and "value" in e}
    async with async_session_factory() as session:
        # Serialize replay writers for a house, including concurrent server processes.
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:house))"), {"house": house_id}
        )
        await session.execute(
            insert(DeliveryReceipt)
            .values(
                house_id=house_id, device_id=device_id, stream_id=payload["stream_id"], event_id=0
            )
            .on_conflict_do_nothing()
        )
        cursor = await session.scalar(
            select(DeliveryReceipt)
            .where(
                DeliveryReceipt.house_id == house_id,
                DeliveryReceipt.device_id == device_id,
                DeliveryReceipt.stream_id == payload["stream_id"],
            )
            .with_for_update()
        )
        pending = undelivered_contiguous(events, cursor.event_id)
        for event in pending:
            if int(event["event_id"]) > cursor.event_id:
                # Original client seq remains in raw_json. Legacy seq/ts dedup
                # cannot identify the durable journal across client restarts.
                await handle_event(
                    house_id,
                    device_id,
                    event,
                    session=session,
                    write_cache=False,
                    deduplicate_seq=False,
                )
                cursor.event_id = int(event["event_id"])
        await session.commit()
        # Redis is an acceleration cache; never expose an uncommitted replay.
        if affected:
            rows = await session.execute(
                select(CurrentState).where(
                    CurrentState.house_id == house_id, CurrentState.ga.in_(affected)
                )
            )
            for state in rows.scalars():
                await _write_redis(
                    house_id,
                    state.ga,
                    {
                        "ts": state.ts.timestamp(),
                        "value": state.value,
                        "datatype": state.datatype,
                        "server_received_ts": state.server_received_ts.isoformat(),
                    },
                )
    from cottage_monitoring.deps import mqtt_client

    # Failure here is safe: client retries and the committed identities dedupe.
    await mqtt_client.publish(
        ack_topic,
        json.dumps({"stream_id": payload["stream_id"], "batch_id": payload["batch_id"]}),
        qos=1,
    )
