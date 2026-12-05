"""Reliable receiver: all-or-nothing validation, durable dedupe and ACK boundary."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from cottage_monitoring.mqtt.topic_parser import MessageType, parse_topic
from cottage_monitoring.services import delivery_service as svc


def batch():
    return {
        "stream_id": "journal-a",
        "batch_id": "1:1",
        "events": [
            {
                "event_id": "1",
                "ts": 1700000000,
                "ga": "1/2/3",
                "value": 42,
            }
        ],
    }


def test_history_topic_and_validation():
    assert (
        parse_topic("dev/cm/home/lm/v1/history/batch", "dev/").message_type
        == MessageType.HISTORY_BATCH
    )
    assert parse_topic("cm/home/lm/v1/history/ack") is None
    assert svc.validate_batch(batch()) == batch()["events"]


@pytest.mark.parametrize(
    "field,value", [("event_id", None), ("ts", float("nan")), ("ts", True), ("ga", 2)]
)
def test_invalid_event_rejects_entire_batch(field, value):
    payload = batch()
    payload["events"].append({**payload["events"][0], field: value})
    with pytest.raises(ValueError):
        svc.validate_batch(payload)


@pytest.mark.asyncio
@pytest.mark.parametrize("duplicate", [False, True])
async def test_ack_after_commit_and_duplicate_skips_event(monkeypatch, duplicate):
    calls = []
    session = AsyncMock()
    receipt = MagicMock()
    receipt.scalar_one_or_none.return_value = None if duplicate else "1"
    states = MagicMock()
    states.scalars.return_value = []
    session.execute.side_effect = [MagicMock(), receipt, states]
    session.scalar.return_value = SimpleNamespace(event_id=1 if duplicate else 0)
    session.commit.side_effect = lambda: calls.append("commit")
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=session)
    manager.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(svc, "async_session_factory", lambda: manager)
    event = AsyncMock()
    monkeypatch.setattr(svc, "handle_event", event)
    publisher = AsyncMock(side_effect=lambda *a, **k: calls.append("ack"))
    from cottage_monitoring import deps

    monkeypatch.setattr(deps.mqtt_client, "publish", publisher)
    await svc.handle_history_batch("home", "lm", batch(), "cm/home/lm/v1/history/ack")
    assert calls == ["commit", "ack"]
    assert event.await_count == (0 if duplicate else 1)
    if not duplicate:
        assert event.call_args.kwargs["write_cache"] is False
        assert event.call_args.kwargs["deduplicate_seq"] is False


@pytest.mark.asyncio
async def test_failed_commit_never_acknowledges(monkeypatch):
    session = AsyncMock()
    receipt = MagicMock()
    receipt.scalar_one_or_none.return_value = "1"
    session.execute.side_effect = [MagicMock(), receipt]
    session.scalar.return_value = SimpleNamespace(event_id=0)
    session.commit.side_effect = RuntimeError("disk failed")
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=session)
    manager.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr(svc, "async_session_factory", lambda: manager)
    monkeypatch.setattr(svc, "handle_event", AsyncMock())
    from cottage_monitoring import deps

    publish = AsyncMock()
    monkeypatch.setattr(deps.mqtt_client, "publish", publish)
    with pytest.raises(RuntimeError, match="disk failed"):
        await svc.handle_history_batch("home", "lm", batch(), "ack")
    publish.assert_not_awaited()


@pytest.mark.parametrize(
    "ids,highwater,accepted",
    [
        ([1, 2], 0, [1, 2]),
        ([1, 2], 2, []),
        ([1, 2, 3], 2, [3]),
    ],
)
def test_contiguous_retry_and_uncommitted_ids(ids, highwater, accepted):
    events = [{"event_id": str(value)} for value in ids]
    assert [int(e["event_id"]) for e in svc.undelivered_contiguous(events, highwater)] == accepted


@pytest.mark.parametrize("ids,highwater", [([2], 0), ([1, 3], 0), ([4, 5], 2)])
def test_out_of_order_batch_cannot_skip_uncommitted_id(ids, highwater):
    with pytest.raises(ValueError, match="history gap"):
        svc.undelivered_contiguous([{"event_id": str(value)} for value in ids], highwater)
