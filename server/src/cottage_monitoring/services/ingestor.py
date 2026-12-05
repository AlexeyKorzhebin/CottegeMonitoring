"""MQTT message dispatcher — routes messages to appropriate services."""

from __future__ import annotations

import json
import math
import time

import aiomqtt
import structlog

from cottage_monitoring.config import settings
from cottage_monitoring.mqtt.topic_parser import MessageType, parse_topic

logger = structlog.get_logger(__name__)


def is_fresh_live_event(message, msg_type, payload: dict) -> bool:
    """Only current, non-retained sensor events establish device liveness.

    LWT timestamps describe connection setup, not disconnect; never order
    live offline against them. Retained status is replay, not a transition.
    """
    if getattr(message, "retain", False):
        return False
    if msg_type == MessageType.EVENT:
        events = [payload]
    elif msg_type in (MessageType.EVENT_BATCH, MessageType.HISTORY_BATCH):
        events = payload.get("events", [])
        if not isinstance(events, list):
            return False
    else:
        return False
    now = time.time()
    return any(
        isinstance(evt, dict)
        and evt.get("ga") is not None and "value" in evt
        and isinstance(evt.get("ts"), (int, float))
        and not isinstance(evt["ts"], bool)
        and math.isfinite(evt["ts"])
        and -30 <= now - evt["ts"] <= 120
        for evt in events
    )


async def handle_message(message: aiomqtt.Message) -> None:
    """Parse MQTT topic and dispatch to the correct service handler."""
    topic_str = str(message.topic)
    if topic_str.endswith("/v1/history/ack"):
        logger.debug("history_ack_ignored", topic=topic_str)
        return
    parsed = parse_topic(topic_str, prefix=settings.mqtt_topic_prefix)
    if parsed is None and not settings.mqtt_topic_prefix and topic_str.startswith("dev/"):
        parsed = parse_topic(topic_str, prefix="dev/")
        if parsed is not None and parsed.message_type == MessageType.HISTORY_BATCH:
            logger.debug("foreign_history_ignored", topic=topic_str)
            return
    if parsed is None:
        logger.warning("unknown_topic", topic=topic_str)
        return

    try:
        payload = json.loads(message.payload)
    except (json.JSONDecodeError, TypeError):
        logger.warning("invalid_json", topic=topic_str)
        return

    # Retained diagnostics are not telemetry or an online/offline transition.
    # Do not let stale health replay refresh last_seen or mask a stale alert.
    if parsed.message_type == MessageType.HEALTH:
        logger.debug("health_diagnostic_received", topic=topic_str)
        return

    if not isinstance(payload, dict):
        logger.warning("invalid_payload", topic=topic_str)
        return

    if parsed.message_type == MessageType.STATUS and getattr(message, "retain", False):
        logger.info("retained_status_ignored", topic=topic_str)
        return

    house_id = parsed.house_id
    device_id = parsed.device_id
    msg_type = parsed.message_type

    from cottage_monitoring.metrics import MESSAGES_TOTAL

    MESSAGES_TOTAL.labels(house_id=house_id, message_type=msg_type.value).inc()

    from cottage_monitoring.services.house_service import ensure_device, ensure_house, is_house_active

    fresh_event = is_fresh_live_event(message, msg_type, payload)
    telemetry = msg_type in (MessageType.EVENT, MessageType.EVENT_BATCH, MessageType.HISTORY_BATCH)
    if msg_type == MessageType.HISTORY_BATCH:
        from cottage_monitoring.services.delivery_service import validate_batch

        validate_batch(payload)
    touch_last_seen = fresh_event if telemetry else True
    await ensure_house(house_id, touch_last_seen=touch_last_seen)
    device = await ensure_device(house_id, device_id, touch_last_seen=touch_last_seen)

    # CMD_ACK and RPC_RESP are responses to our requests — always process them
    if msg_type not in (MessageType.STATUS, MessageType.CMD_ACK, MessageType.RPC_RESP):
        active = await is_house_active(house_id)
        if not active:
            logger.warning("message_for_inactive_house", house_id=house_id, message_type=msg_type.value)
            return

    if msg_type == MessageType.HISTORY_BATCH:
        from cottage_monitoring.services.delivery_service import handle_history_batch

        await handle_history_batch(
            house_id, device_id, payload, topic_str.rsplit("/", 1)[0] + "/ack"
        )
    elif msg_type == MessageType.STATE:
        from cottage_monitoring.services.state_service import handle_state

        await handle_state(house_id, device_id, parsed.params["ga"], payload)
    elif msg_type == MessageType.STATE_BATCH:
        from cottage_monitoring.services.state_service import handle_states_batch

        await handle_states_batch(house_id, device_id, payload)
    elif msg_type == MessageType.EVENT:
        from cottage_monitoring.services.event_service import handle_event

        await handle_event(house_id, device_id, payload)
    elif msg_type == MessageType.EVENT_BATCH:
        from cottage_monitoring.services.event_service import handle_events_batch

        await handle_events_batch(house_id, device_id, payload)
    elif msg_type == MessageType.META_FULL:
        from cottage_monitoring.services.schema_service import handle_full_meta

        await handle_full_meta(house_id, device_id, payload)
    elif msg_type == MessageType.META_CHUNK:
        from cottage_monitoring.services.schema_service import handle_chunk_meta

        await handle_chunk_meta(house_id, device_id, parsed.params["chunk_no"], payload)
    elif msg_type == MessageType.STATUS:
        from cottage_monitoring.services.house_service import handle_status

        await handle_status(house_id, device_id, payload)
    elif msg_type == MessageType.CMD_ACK:
        from cottage_monitoring.services.command_service import handle_ack

        logger.info("cmd_ack_received", house_id=house_id, request_id=parsed.params["request_id"], topic=topic_str)
        await handle_ack(house_id, parsed.params["request_id"], payload)
    elif msg_type == MessageType.RPC_RESP:
        from cottage_monitoring.services.rpc_service import handle_rpc_response

        await handle_rpc_response(
            house_id, parsed.params["client_id"], parsed.params["request_id"], payload
        )

    # Successful current sensor events recover a stale/offline device naturally.
    # Live LWT still applies immediately, even with a connection-time timestamp.
    if fresh_event and device.online_status != "online":
        from cottage_monitoring.services.house_service import handle_status

        await handle_status(house_id, device_id, {"status": "online"})

    logger.debug(
        "message_processed", house_id=house_id, device_id=device_id,
        message_type=msg_type.value, topic=topic_str,
    )
