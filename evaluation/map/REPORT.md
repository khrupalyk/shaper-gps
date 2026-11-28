# Map UI verification — 2026-11-06

**Update:** live ORS verification is now complete with the configured key. See
[real-route results, fit scores and gallery](LIVE-REPORT.md). The keyless/deferred
statements below describe the initial verification run.

Implemented the attached figure-route specification in `map_ui/` and
`route_planner/`, served independently on port 8002. The cooperating generator API runs internally on port 8000. Local verification is complete. The user explicitly deferred live
ORS checks until they configure their key.

## Automated evidence

- **81 Python tests passed**, including the original geometry checks and 34 map tests. See [command output](pytest.txt).
- Map tests cover input validation, zero area/self-intersections, AEQD orientation,
  scale, clockwise rotation, high latitude/dateline round trips against pyproj,
  ordered anchors, closure and waypoint budgets, geometric quality flags,
  refinement, malformed/disconnected provider output, per-mode requests,
  timeouts, missing/rejected keys, minutely and daily quotas, generator proxy
  failures, persistent cache expiry/invalidation and concurrent deduplication.
- **4 browser check groups passed**, with no external routing calls:
  browser/backend projection parity, coordinate/size/rotation behavior, parsed
  GPX and GeoJSON provenance, and 750 ms coalescing/abort/stale success/error
  behavior. [Screenshot](browser-checks.png). Reproduce with
  `tests/map_fixture_server.py` and its `/browser-tests` page.
- Built a wheel offline, extracted it outside the project, and imported the map
  package from that extracted wheel. Its index, JavaScript, vendored Leaflet,
  health and outline-validation endpoints work without a model or API key.
  Static path traversal to `.env` returned 404. This verifies the installed asset
  layout, not a container/cloud deployment.
- Verified Leaflet asset checksums and YAML structure, including an optional
  map profile, persistent route volume, outbound map network, and unchanged
  internal-only networks for both inference containers.

## Browser interaction evidence

Tested the production app with real OSM raster tiles, and the explicitly labeled
port-8003 fixture for route-result interactions. Fixture paths are synthetic;
they do **not** demonstrate street access, recognition or real routing quality.

- Production map → existing local generator: “star” returned **128 points**, with
  Twemoji source, CC-BY-4.0 license, and clickable credit. No routing key was needed
  for this generation/placement flow. [Desktop screenshot](map-desktop.png).
- JSON object paste accepted a four-point square with CC0 metadata. Uploading the
  existing `examples/ukraine-256.json` accepted and rendered all **256 points**.
- Dragging changed the center from approximately `[-0.1276,51.5072]` to
  `[-0.1104,51.5125]`. Pulling the handle reduced size from **2,000 m** to roughly
  **1,406 m**. A keyboard change updated rotation from **0° to 1°**.
- Numeric size entry set **2,500 m**; Bicycle selection updated the selected mode
  and refreshed duration. Location search returned the fixture result.
- Both export buttons produced actual downloaded files. Python parsed the GPX
  XML and GeoJSON: **9 route vertices**, repeated closing vertex, bicycle mode,
  source credit and CC0 metadata retained. Copies are
  [GPX](fixture-figure-route.gpx) and [GeoJSON](fixture-figure-route.geojson).
- Example synthetic square result: **10.01 km**, **37 min**, **58 m** deviation,
  **1.00×** length ratio. The uploaded Ukraine fixture yielded **9.20 km**,
  **34 min**, **77 m**, **0.78×**. These values are UI fixture measurements only.
  [Labeled screenshot](fixture-desktop.png).
- Checked the desktop layout and a **390 px** mobile breakpoint. The mobile map
  appears above the scrollable controls. [Mobile screenshot](map-mobile.png).

## Deferred / unavailable verification

- **No live ORS requests were made:** no API key is configured. At the user's
  request, real street-grid, irregular-network and barrier checks are deferred.
  Therefore there are no live route screenshots or real fidelity/access scores.
  `scripts/check_live_routes.py` prepares all six location/mode cases and writes
  actual results/errors to `evaluation/map/live-results.json` after setup. Its
  missing-key guard was exercised and exited with a clear message before any
  routing calls.
- Docker's CLI exists, but its Compose plugin and daemon are unavailable here.
  The container was **not built or run**. YAML/network structure and the packaged
  Python application were checked separately. No cloud performance is claimed.

## Requirement audit

| Requirement | Evidence / status |
| --- | --- |
| Separate app, existing generator preserved | Separate packages/port, existing tests pass |
| Paste/upload arrays and generator integration | Browser flows above; real generator star |
| Search, click/drag placement, resize, rotation, both modes | Browser interactions; mocked profiles asserted |
| Immediate preview, release debounce, stale protection | Browser checks + interaction results |
| Intended versus routed layers and measurements | Labeled fixture screenshot + response tests |
| Ordered bounded anchors, one refinement, fixed placement | Geometry/service code and refinement tests |
| Closed provider geometry, explicit failures | Parse validation and malformed/disconnected tests |
| GPX/GeoJSON exports with metadata | Downloaded artifacts parsed and retained |
| Server-only key, independent imports, setup instructions | Missing-key tests, config checks, actual keyless UI |
| 24-hour persistent cache, deduplication, throttling | Cache/concurrency/rate-limit tests |
| Compose packaging and persistent volumes | Files prepared; structure checked; container execution unavailable |
| Real routes across three environments in both modes | Explicitly deferred by user; runnable check script supplied |

Street fitting remains an approximation constrained by mapped paths. A valid
route and low deviation are not proof of a recognizable drawing. The generator's
existing recognition limitations also remain applicable.
