# Live routing verification — 2026-11-06

The local map service loaded the user-configured ORS key from `.env`. Authentication,
real geocoding and walking/bicycle directions work. No credentials are present in
these artifacts. The production app is served at http://127.0.0.1:8002/.

All **6 of 6** frozen requests returned finite, continuous closed route geometries
through all anchors. Only **2 of 6** met the configured geometric fit thresholds;
these are separate checks. No shape-recognition score was inferred from validity.

All tests used the same ten-point star, fixed placement/rotation, 1,500 m bounding-box
size and 150 m snapping tolerance. A poor fit means deviation >150 m or length
ratio >1.5. Poor initial fits received the single permitted refinement attempt.

| Location | Mode | Distance km | Duration min | P95 deviation m | Length ratio | Fit | Passes |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| Barcelona Eixample | walking | 7.21 | 86 | 104 | 1.30× | Within thresholds | 1 |
| Barcelona Eixample | bicycle | 11.43 | 53 | 128 | 2.06× | Poor | 2 |
| Edinburgh Old Town | walking | 7.61 | 91 | 128 | 1.37× | Within thresholds | 1 |
| Edinburgh Old Town | bicycle | 12.75 | 66 | 173 | 2.29× | Poor | 2 |
| London Thames | walking | 11.72 | 141 | 189 | 2.11× | Poor | 2 |
| London Thames | bicycle | 15.17 | 78 | 188 | 2.73× | Poor | 2 |

The street grid preserves a recognizable star most clearly on foot. Cycling routes
include more detours and retracing. The river-barrier placement requires crossings
that distort both modes. These visual observations describe these placements;
they do not establish that every figure/location will be recognizable. Access
restrictions are supplied by ORS/OSM and were not independently surveyed on site.

Measured uncached API calls took **0.249–1.020 s**,
median **0.585 s**, including hosted ORS requests/refinement. Repeating all
six requests returned cached results with median **3 ms**. These are
local application + hosted routing measurements, not CPU-only model benchmarks
or measured cloud-server performance.

## Artifacts

- [Raw uncached results and full route geometries](live-results.json)
- [Repeated cached results](live-cache-results.json)
- [SVG gallery: intended versus actual routes](live-gallery.svg)
- [PNG gallery](live-gallery.png)
- [Live walking UI screenshot](live-walking.png)
- [Live bicycle UI screenshot and poor-fit warning](live-bicycle.png)

The UI was also exercised through real location search for “Barcelona Eixample”.
That search selected approximately `[2.1595,41.3913]`, slightly different from the
frozen grid-case center `[2.1624,41.3912]`. At this UI placement, walking returned
**7.07 km / 85 min / 61 m deviation / 1.27× ratio**; bicycle returned
**11.06 km / 49 min / 167 m deviation / 1.99× ratio**, with the poor-fit warning
shown. These screenshot values therefore differ from the frozen-case table.

Reproduce with the running keyed service:

```sh
.venv/bin/python scripts/check_live_routes.py
.venv/bin/python scripts/render_route_gallery.py
```

The gallery renderer reads saved results and makes no API calls. Existing mocked
checks remain described in [the initial verification report](REPORT.md). Docker
container execution remains unverified; this turn ran the native local service.
