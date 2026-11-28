"""Server-only openrouteservice adapter. No provider response bodies in errors."""
import asyncio
from collections import deque
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
import time

import httpx


class RouteError(Exception):
    def __init__(self, message, status=502, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class RateLimiter:
    def __init__(self, per_minute=20):
        self.limit = per_minute
        self.calls = deque()
        self.cooldown = 0.0
        self.lock = asyncio.Lock()

    async def acquire(self):
        async with self.lock:
            now = time.monotonic()
            while self.calls and self.calls[0] <= now-60:
                self.calls.popleft()
            wait = max(0, self.cooldown-now)
            if len(self.calls) >= self.limit:
                wait = max(wait, self.calls[0]+60-now)
            if wait > 0:
                raise RouteError("Routing rate limit reached. Try again shortly.", 429, math.ceil(wait))
            self.calls.append(now)


class ORSProvider:
    def __init__(self, key, client=None, per_minute=20):
        self.key = key
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10))
        self.limiter = RateLimiter(per_minute)

    async def request(self, method, path, **kwargs):
        if not self.key:
            raise RouteError("Set ORS_API_KEY on the map server to enable routing and location search.", 503)
        await self.limiter.acquire()
        try:
            response = await self.client.request(method, "https://api.heigit.org"+path,
                headers={"Authorization": self.key, "User-Agent": "Shaper-Map/1.0"}, **kwargs)
        except httpx.TimeoutException:
            raise RouteError("The routing provider timed out. Try again.", 504) from None
        except httpx.HTTPError:
            raise RouteError("The routing provider is unavailable.", 502) from None
        quota_exhausted = response.status_code == 403 and response.headers.get("x-ratelimit-remaining") == "0"
        if response.status_code == 403 and not quota_exhausted:
            try:
                body = json.dumps(response.json()).lower()
                quota_exhausted = "quota" in body and ("exceed" in body or "exhaust" in body)
            except ValueError:
                pass
        if response.status_code == 429 or quota_exhausted:
            default_wait = 60
            if quota_exhausted:
                try:
                    default_wait = max(1, math.ceil(float(response.headers["x-ratelimit-reset"])-time.time()))
                except (KeyError, ValueError, OverflowError):
                    default_wait = 86400
            value = response.headers.get("Retry-After", str(default_wait))
            try:
                seconds = max(1, math.ceil(float(value)))
            except (ValueError, OverflowError):
                try:
                    seconds = max(1, math.ceil((parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds()))
                except (TypeError, ValueError):
                    seconds = 60
            self.limiter.cooldown = time.monotonic()+seconds
            raise RouteError("The provider quota is exhausted. Retry after the indicated delay.", 429, seconds)
        if response.status_code in (401, 403):
            raise RouteError("The routing API key was rejected. Check the server configuration.", 503)
        if response.status_code in (400, 404):
            raise RouteError("No continuous route found near these anchors. Move, resize, or increase snapping tolerance.", 422)
        if not response.is_success:
            raise RouteError("The routing provider returned an error.")
        try:
            return response.json()
        except ValueError:
            raise RouteError("The routing provider returned malformed JSON.") from None

    async def directions(self, coordinates, mode, tolerance):
        profile = {"walking": "foot-walking", "bicycle": "cycling-regular"}[mode]
        if not 4 <= len(coordinates) <= 50:
            raise ValueError("Routing needs 3–49 anchors plus closure.")
        return await self.request("POST", f"/openrouteservice/v2/directions/{profile}/geojson", json={
            "coordinates": coordinates, "radiuses": [tolerance]*len(coordinates),
            "instructions": False, "elevation": False, "options": {"avoid_features": ["ferries"]}})

    async def search(self, query):
        data = await self.request("GET", "/pelias/v1/search", params={"text": query, "size": 5})
        try:
            results = []
            for f in data["features"]:
                center, label = f["geometry"]["coordinates"], f["properties"]["label"]
                if f["geometry"]["type"] != "Point" or not isinstance(label, str) or len(center) != 2:
                    raise ValueError()
                if any(not isinstance(n, (float, int)) or not math.isfinite(n) for n in center) or abs(center[0]) > 180 or abs(center[1]) > 85:
                    raise ValueError()
                results.append({"label": label, "center": center})
            return results
        except (KeyError, TypeError, ValueError):
            raise RouteError("The location provider returned malformed results.") from None
