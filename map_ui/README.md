# Figure routes

Separate Leaflet map app on **http://127.0.0.1:8002**. Import normalized figure
coordinates, place/drag/resize/rotate them, then fit their outline to walking or
bicycle paths using openrouteservice. The cooperating figure generator runs internally on port 8000.

## Run locally

```sh
uv pip install --python .venv/bin/python -r requirements.lock
.venv/bin/python -m shaper
```

The launcher starts the map and its local model services. Routing and location
search show setup instructions until a key is configured. For coordinate imports
without model services, run `uvicorn route_planner.api:app --port 8002` separately;
this serves the same map implementation.

Get a free Standard API key from [openrouteservice](https://openrouteservice.org/).
Create `.env` in the project root (or copy `.env.example` if it does not exist):

```dotenv
ORS_API_KEY=your-key-here
```

Restart the map server. `.env` is loaded at startup; existing environment variables
take precedence. Never put the key in frontend code or URLs. `.env` is excluded
from version control and Docker build contexts. No account creation or paid API
subscription is performed by this project. Check current quotas in your account.

## Use

1. Describe an object using the running generator, or paste/upload a JSON array
   such as `[[-1,-1],[1,-1],[1,1],[-1,1]]`. Existing `{ "points": [...],
   "provenance": {...} }` exports also work. A clearly named example star is shown
   initially; failed generation never substitutes it for the requested figure.
2. Search for a place, or pan/zoom and click the map to place the figure's center.
   Drag the outline or its center dot to move it. Drag the square corner handle
   to resize. Size is the longest original bounding-box dimension before rotation,
   from 100 m to 20 km. Aspect ratio is preserved. Rotation is clockwise.
3. Select Walking or Bicycle. Editing immediately clears the previous route;
   routing begins 750 ms after release. Tolerance controls how far each anchor
   may snap to a mapped path. If routing fails, move/resize the figure or change
   tolerance and calculate again.
4. Compare the orange intended outline with the green route. Export the current
   actual route as GPX or GeoJSON. Export controls disappear when placement changes.

Input is 3–16,384 finite `[x,y]` pairs within [-1,1], x east and y north. Import
strips one repeated closing point and centers the bounding box for placement.
Self-intersecting/zero-area figures are rejected by the server, even without a key.
Route geometry has the provider's vertex count; it is not resampled to the input N.
Credits are displayed and retained in both exports.

## Fitting and limitations

The browser and server use the same spherical azimuthal equidistant projection
(radius 6,371,008.8 m). Centers support latitudes -85° to 85°. GeoJSON uses
`[longitude, latitude]`; Leaflet display coordinates use `[latitude, longitude]`.
Dateline display is unwrapped around the chosen center.

The fitter selects up to 24 anchors in contour order, retaining simplified corners
and filling perimeter gaps. ORS routes the anchors using `foot-walking` or
`cycling-regular`, without reordering. A poor fit permits one refinement with
anchors added in the worst missed sections (49 unique anchors maximum + closure).
The best valid result is chosen by deviation, then length ratio. The entire
figure's center, size, and rotation remain fixed. Ferries are excluded.

Deviation is the symmetric 95th percentile of distances between uniformly sampled
intended and routed perimeters (256–2,048 samples per line). Length ratio is routed
geometry length / intended perimeter. A deviation above snapping tolerance or a
ratio above 1.5 marks a poor fit. These are geometric diagnostics, not a recognition
score. Available streets may remove details, require retracing, or prevent any
route. All anchors and closure must be present in one provider LineString;
disconnected responses fail rather than adding synthetic connectors.

## Configuration and API

| Variable | Default |
| --- | --- |
| `ORS_API_KEY` | empty; routing/search disabled |
| `ORS_CALLS_PER_MINUTE` | 20; shared directions + search limit per process |
| `SHAPER_GENERATOR_URL` | `http://127.0.0.1:8000` |
| `ROUTE_CACHE_PATH` | `.cache/routes/routes.sqlite3` |
| `MAP_TILE_URL` | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` |
| `MAP_TILE_ATTRIBUTION` | linked OpenStreetMap credit |
| `MAP_UI_DIR` | project `map_ui/` directory |

`POST /fit-route`:

```json
{"points":[[-1,-1],[1,-1],[1,1],[-1,1]],"center":[-0.1276,51.5072],"size_m":2000,"rotation_deg":0,"mode":"walking","tolerance_m":100}
```

Returns `ideal` and `route` GeoJSON LineStrings, `anchors`, `distance_m`,
`duration_s`, `fit` (`deviation_p95_m`, `length_ratio`, `poor_fit`, `tolerance_m`),
`mode`, `cached`, `attempts`, algorithm/provider metadata, and provenance.
`GET /config` exposes readiness and tile configuration without credentials;
`GET /health` checks liveness; `GET /search?q=...` searches locations on submission;
`POST /generate` proxies `{text,points}` to the generator; `POST /validate-figure`
validates `{points,provenance?}` independently of routing.

Errors are 422 invalid outline/placement or unavailable path, 429 rate limit/busy
with Retry-After, 502 malformed/unavailable provider response, 503 missing/rejected
key or unavailable generator, and 504 timeout. Provider details and keys are never
included in error messages. POST bodies are limited to 2 MB.

Successful fits are cached for 24 hours (maximum 5,000 entries). Keys cover exact
geometry, all placement/routing parameters, provider, and algorithm version.
Provenance comes from the current request. Identical active requests share one
task; browser cancellation does not cancel that shared provider call. Stale
responses cannot overwrite newer edits. Rate limits never trigger an automatic
retry loop. Run **one worker** so deduplication and provider throttling are shared.

## Compose

```sh
docker compose up --build -d
```

The single CPU container includes the map and cooperating models. Only port 8002
is published, bound to localhost; caches use a persistent volume and assets are
read-only mounts. The default internal network supports offline figure generation.
ORS routing/search need outbound networking and `ORS_API_KEY`; browser basemap
tiles load separately. See the [deployment guide](../deploy/README.md).

Maps and routing require internet. Leaflet 1.9.4 JS/CSS/license are vendored locally;
standard OSM tiles have no key requirement for modest interactive use, but are
best-effort and prohibit prefetch/offline downloading. Browser cache and Referer
headers are preserved; attribution is visible. Configure another tile provider
when needed, following its terms. Sources:
[OSM policy](https://operations.osmfoundation.org/policies/tiles/),
[ORS directions](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/).

## Verification

```sh
.venv/bin/python -m pytest tests -q
# Explicit fixture only; no actual road routing:
.venv/bin/python -m uvicorn tests.map_fixture_server:app --port 8003
```

Open `http://127.0.0.1:8003/browser-tests` for deterministic JS checks (projection
parity, exports, debounce, cancellation and stale responses), and port 8003's root
for the visibly labeled synthetic route fixture. Production port 8002 never loads
fixture data. See [verification results](../evaluation/map/REPORT.md).

After configuring a real key, run the six public-location checks:

```sh
.venv/bin/python scripts/check_live_routes.py
```

This records both modes on a grid, irregular network and river barrier, retaining
errors and fit measurements. Inspect the resulting geometry on the map before
judging quality. Mocked UI checks do not prove real access restrictions or fidelity.

The local map generator selects known outlines and reviewed poses, and uses Qwen and a studio-image cutout for other descriptions. The map shows spelling corrections and source attribution. [Application launch instructions](../README.md) · [Service evaluation](../evaluation/service/README.md)
