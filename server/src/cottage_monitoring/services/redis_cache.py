"""Redis cache wrapper for current state."""

import json
from typing import Any

import redis.asyncio as redis


class RedisCache:
    """Redis wrapper for caching house state data (HSET/HGET by house_id and ga)."""

    def __init__(self, redis_url: str) -> None:
        self._redis_url = redis_url
        self._client: redis.Redis | None = None

    async def connect(self) -> None:
        """Create Redis connection."""
        self._client = redis.Redis.from_url(self._redis_url, decode_responses=True)

    async def disconnect(self) -> None:
        """Close Redis connection."""
        if self._client:
            await self._client.aclose()
            self._client = None

    def _key(self, house_id: str) -> str:
        return f"state:{house_id}"

    async def set_state(self, house_id: str, ga: str, data: dict[str, Any]) -> None:
        """HSET to key state:{house_id}, field {ga}, value JSON-serialized."""
        if not self._client:
            raise RuntimeError("Redis not connected. Call connect() first.")
        key = self._key(house_id)
        value = json.dumps(data)
        # Commit/cache scheduling can invert writes. Compare source time first,
        # then the committed observation time when events share a timestamp.
        await self._client.eval(
            """
            local old = redis.call('HGET', KEYS[1], ARGV[1])
            local incoming = cjson.decode(ARGV[2])
            if old then
                local ok, current = pcall(cjson.decode, old)
                if ok then
                    local ct = tonumber(current.ts) or 0
                    local it = tonumber(incoming.ts) or 0
                    if ct > it then return 0 end
                    if ct == it and (current.server_received_ts or '') >
                                     (incoming.server_received_ts or '') then return 0 end
                end
            end
            redis.call('HSET', KEYS[1], ARGV[1], ARGV[2])
            return 1
            """,
            1,
            key,
            ga,
            value,
        )

    async def get_state(self, house_id: str, ga: str) -> dict[str, Any] | None:
        """HGET from state:{house_id}, field {ga}. Returns dict or None."""
        if not self._client:
            raise RuntimeError("Redis not connected. Call connect() first.")
        key = self._key(house_id)
        value = await self._client.hget(key, ga)
        if value is None:
            return None
        return json.loads(value)

    async def get_all_states(self, house_id: str) -> dict[str, dict[str, Any]]:
        """HGETALL from state:{house_id}. Returns {ga: data_dict}."""
        if not self._client:
            raise RuntimeError("Redis not connected. Call connect() first.")
        key = self._key(house_id)
        raw = await self._client.hgetall(key)
        return {ga: json.loads(val) for ga, val in raw.items()}

    async def delete_state(self, house_id: str, ga: str) -> None:
        """HDEL from state:{house_id}, field {ga}."""
        if not self._client:
            raise RuntimeError("Redis not connected. Call connect() first.")
        key = self._key(house_id)
        await self._client.hdel(key, ga)

    @property
    def is_connected(self) -> bool:
        """Whether Redis connection is active."""
        return self._client is not None

    async def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        """Increment counter and set TTL on first increment."""
        if not self._client:
            raise RuntimeError("Redis not connected. Call connect() first.")
        count = await self._client.incr(key)
        if count == 1:
            await self._client.expire(key, ttl_seconds)
        return int(count)
