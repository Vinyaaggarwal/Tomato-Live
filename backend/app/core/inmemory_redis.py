import asyncio
import math
import time
from collections import defaultdict
from typing import Any


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


class InMemoryPipeline:
    def __init__(self, redis: "InMemoryRedis") -> None:
        self._redis = redis
        self._ops: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def geoadd(self, key: str, values: tuple[float, float, str]) -> "InMemoryPipeline":
        self._ops.append(("geoadd", (key, values), {}))
        return self

    def hset(self, key: str, mapping: dict[str, str] | None = None, **kwargs: Any) -> "InMemoryPipeline":
        self._ops.append(("hset", (key,), {"mapping": mapping, **kwargs}))
        return self

    def expire(self, key: str, seconds: int) -> "InMemoryPipeline":
        self._ops.append(("expire", (key, seconds), {}))
        return self

    async def execute(self) -> list[Any]:
        results = []
        for method, args, kwargs in self._ops:
            fn = getattr(self._redis, method)
            results.append(await fn(*args, **kwargs))
        self._ops.clear()
        return results


class InMemoryPubSub:
    def __init__(self, redis: "InMemoryRedis") -> None:
        self._redis = redis
        self._channels: set[str] = set()
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    async def subscribe(self, *channels: str) -> None:
        for ch in channels:
            self._channels.add(ch)
            self._redis._subscribers[ch].append(self._queue)

    async def unsubscribe(self, *channels: str) -> None:
        for ch in channels:
            self._channels.discard(ch)
            if self._queue in self._redis._subscribers[ch]:
                self._redis._subscribers[ch].remove(self._queue)

    async def get_message(self, ignore_subscribe_messages: bool = True, timeout: float = 0.1) -> dict[str, Any] | None:
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    async def aclose(self) -> None:
        await self.unsubscribe(*list(self._channels))


class InMemoryRedis:
    """In-process async Redis implementation for local development without an external Redis server."""

    def __init__(self) -> None:
        self._geo: dict[str, dict[str, tuple[float, float]]] = defaultdict(dict)
        self._hashes: dict[str, dict[str, str]] = defaultdict(dict)
        self._counters: dict[str, int] = {}
        self._expiries: dict[str, float] = {}
        self._streams: dict[str, list[tuple[str, dict[str, str]]]] = defaultdict(list)
        self._stream_cursors: dict[tuple[str, str], int] = defaultdict(int)
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> list[int]:
        """Atomic in-memory execution for the fixed-window rate limiter Lua script."""
        if numkeys < 1 or len(keys_and_args) < 2:
            raise ValueError("Invalid eval arguments")
        key = str(keys_and_args[0])
        window_seconds = int(keys_and_args[1])
        async with self._lock:
            now = time.time()
            exp = self._expiries.get(key)
            if exp is not None and now >= exp:
                self._counters.pop(key, None)
                self._expiries.pop(key, None)
            current = self._counters.get(key, 0) + 1
            self._counters[key] = current
            if current == 1:
                self._expiries[key] = now + window_seconds
            ttl = max(1, int(self._expiries[key] - now + 0.999))
            return [current, ttl]

    def pipeline(self) -> InMemoryPipeline:
        return InMemoryPipeline(self)

    async def geoadd(self, key: str, values: tuple[float, float, str]) -> int:
        lng, lat, member = values
        self._geo[key][str(member)] = (float(lat), float(lng))
        return 1

    async def zrem(self, key: str, *members: str) -> int:
        removed = 0
        geo_map = self._geo.get(key, {})
        for m in members:
            if str(m) in geo_map:
                del geo_map[str(m)]
                removed += 1
        return removed

    async def geosearch(
        self,
        key: str,
        longitude: float,
        latitude: float,
        radius: float,
        unit: str = "km",
        sort: str = "ASC",
        withdist: bool = False,
    ) -> list[Any]:
        matches: list[tuple[str, float]] = []
        for member, (mlat, mlng) in self._geo.get(key, {}).items():
            dist = _haversine_km(latitude, longitude, mlat, mlng)
            if dist <= radius:
                matches.append((member, dist))
        matches.sort(key=lambda x: x[1], reverse=(sort == "DESC"))
        if withdist:
            return matches
        return [m for m, _ in matches]

    async def hset(self, key: str, key_name: str | None = None, value: str | None = None, mapping: dict[str, str] | None = None) -> int:
        if mapping:
            for k, v in mapping.items():
                self._hashes[key][str(k)] = str(v)
            return len(mapping)
        if key_name is not None and value is not None:
            self._hashes[key][str(key_name)] = str(value)
            return 1
        return 0

    async def hgetall(self, key: str) -> dict[str, str]:
        exp = self._expiries.get(key)
        if exp is not None and time.time() > exp:
            self._hashes.pop(key, None)
            self._expiries.pop(key, None)
            return {}
        return dict(self._hashes.get(key, {}))

    async def expire(self, key: str, seconds: int) -> bool:
        self._expiries[key] = time.time() + seconds
        return True

    async def xadd(self, stream: str, fields: dict[str, str]) -> str:
        msg_id = f"{int(time.time() * 1000)}-{len(self._streams[stream])}"
        self._streams[stream].append((msg_id, dict(fields)))
        return msg_id

    async def xgroup_create(self, stream: str, group: str, id: str = "0", mkstream: bool = True) -> None:
        return None

    async def xreadgroup(
        self,
        groupname: str,
        consumername: str,
        streams: dict[str, str],
        count: int = 10,
        block: int = 1000,
    ) -> list[Any]:
        out = []
        for stream_name in streams:
            cursor = self._stream_cursors[(stream_name, groupname)]
            entries = self._streams[stream_name][cursor : cursor + count]
            if entries:
                self._stream_cursors[(stream_name, groupname)] = cursor + len(entries)
                out.append((stream_name, entries))
        return out

    async def xack(self, stream: str, group: str, msg_id: str) -> int:
        return 1

    async def xautoclaim(
        self,
        name: str,
        groupname: str,
        consumername: str,
        min_idle_time: int,
        start_id: str = "0-0",
        count: int | None = None,
    ) -> tuple[str, list[tuple[str, dict[str, str]]], list[str]]:
        return ("0-0", [], [])

    async def publish(self, channel: str, message: str) -> int:
        queues = self._subscribers.get(channel, [])
        for q in queues:
            await q.put({"type": "message", "channel": channel, "data": message})
        return len(queues)

    def pubsub(self) -> InMemoryPubSub:
        return InMemoryPubSub(self)

    async def aclose(self) -> None:
        return None
