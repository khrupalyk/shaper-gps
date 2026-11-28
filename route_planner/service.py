import asyncio
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time

from shapely.geometry import LineString

from .geometry import (fit_metrics, initial_anchors, outline_geometry, project,
                       refine_anchors, unproject, validate_points)
from .provider import RouteError

ALGORITHM_VERSION = "ors-ordered-anchors-v1"


class RouteCache:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS routes (key TEXT PRIMARY KEY, created REAL, value TEXT)")
        self.db.commit()

    def get(self, key):
        row = self.db.execute("SELECT created, value FROM routes WHERE key=?", (key,)).fetchone()
        return json.loads(row[1]) if row and time.time()-row[0] < 86400 else None

    def put(self, key, value):
        self.db.execute("DELETE FROM routes WHERE created < ?", (time.time()-86400,))
        self.db.execute("INSERT OR REPLACE INTO routes VALUES (?, ?, ?)", (key, time.time(), json.dumps(value, allow_nan=False)))
        self.db.execute("DELETE FROM routes WHERE key IN (SELECT key FROM routes ORDER BY created DESC LIMIT -1 OFFSET 5000)")
        self.db.commit()

    def close(self):
        self.db.close()


def parse_route(data, center, anchors, tolerance):
    try:
        features = data["features"]
        if len(features) != 1:
            raise ValueError()
        feature = features[0]
        geometry, props = feature["geometry"], feature["properties"]
        coords = geometry["coordinates"]
        if geometry["type"] != "LineString" or not 4 <= len(coords) <= 200000:
            raise ValueError()
        if any(not isinstance(p, list) or len(p) != 2 or
               any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) for n in p)
               or abs(p[0]) > 180 or abs(p[1]) > 90 for p in coords):
            raise ValueError()
        route = LineString([project(*p, center) for p in coords])
        if route.length <= 1 or math.dist(route.coords[0], route.coords[-1]) > 1:
            raise ValueError()
        indices = props["way_points"]
        if len(indices) != len(anchors) or indices[0] != 0 or indices[-1] != len(coords)-1:
            raise ValueError()
        if any(type(i) is not int or i < 0 or i >= len(coords) for i in indices) or indices != sorted(indices):
            raise ValueError()
        if any(math.dist(route.coords[i], project(*a, center)) > tolerance+2 for i, a in zip(indices, anchors)):
            raise ValueError()
        segments = props.get("segments")
        if segments is not None and len(segments) != len(anchors)-1:
            raise ValueError()
        distance, duration = props["summary"]["distance"], props["summary"]["duration"]
        if any(isinstance(n, bool) or not isinstance(n, (float, int)) or not math.isfinite(n) or n <= 0 for n in (distance, duration)):
            raise ValueError()
    except (KeyError, TypeError, ValueError, IndexError, OverflowError):
        raise RouteError("The provider did not return a complete closed route through all anchors.") from None
    return geometry, route, distance, duration


class RouteService:
    def __init__(self, provider, cache):
        self.provider, self.cache = provider, cache
        self.inflight = {}

    async def fit(self, request):
        payload = request.model_dump(exclude={"provenance"})
        points = validate_points(payload["points"])
        payload["points"] = points
        key = hashlib.sha256(json.dumps({"request": payload, "provider": "openrouteservice",
            "version": ALGORITHM_VERSION}, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        cached = self.cache.get(key)
        if cached is not None:
            result = cached
            result["cached"] = True
        else:
            task = self.inflight.get(key)
            if task is None:
                if len(self.inflight) >= 8:
                    raise RouteError("The route planner is busy. Retry shortly.", 429, 3)
                task = asyncio.create_task(self._compute_and_cache(key, payload))
                self.inflight[key] = task
                # Retrieve exceptions even if every waiting browser disconnects.
                task.add_done_callback(lambda done: (self.inflight.pop(key, None), None if done.cancelled() else done.exception()))
            result = deepcopy(await asyncio.shield(task))
            result["cached"] = False
        result["provenance"] = request.provenance
        return result

    async def _compute_and_cache(self, key, payload):
        local, ideal_geo = outline_geometry(payload["points"], payload["center"], payload["size_m"], payload["rotation_deg"])
        ideal = LineString(local+[local[0]])
        distances = initial_anchors(ideal)
        result, route = await self._attempt(payload, ideal, ideal_geo, distances)
        result["attempts"] = 1
        if result["fit"]["poor_fit"]:
            refined = refine_anchors(ideal, distances, route)
            try:
                candidate, _ = await self._attempt(payload, ideal, ideal_geo, refined)
                candidate["attempts"] = 2
                if (candidate["fit"]["deviation_p95_m"], candidate["fit"]["length_ratio"]) < (result["fit"]["deviation_p95_m"], result["fit"]["length_ratio"]):
                    result = candidate
                result["attempts"] = 2
            except RouteError as exc:
                # An initial complete provider route is still useful if refinement fails.
                result["attempts"] = 2
                result["refinement_warning"] = str(exc)
        result["algorithm"] = ALGORITHM_VERSION
        result["provider"] = "openrouteservice"
        result["attribution"] = "© openrouteservice.org by HeiGIT | Map data © OpenStreetMap contributors"
        result["created_at"] = time.time()
        self.cache.put(key, result)
        return result

    async def _attempt(self, payload, ideal, ideal_geo, distances):
        center, tolerance = payload["center"], payload["tolerance_m"]
        anchors = [unproject(*ideal.interpolate(d).coords[0], center) for d in distances]
        anchors.append(anchors[0])
        data = await self.provider.directions(anchors, payload["mode"], tolerance)
        geometry, route, distance, duration = parse_route(data, center, anchors, tolerance)
        return {"ideal": ideal_geo, "route": geometry, "anchors": anchors,
                "distance_m": distance, "duration_s": duration, "mode": payload["mode"],
                "fit": fit_metrics(ideal, route, tolerance)}, route
