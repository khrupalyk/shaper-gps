# Port 8002 service verification

The retained stack uses reviewed catalogue outlines, Qwen3 interpretation,
DreamShaper studio images, and U²-Net foreground masks. It serves the map through
port 8002. Raw [recorded requests and coordinates](recorded/records.json) and
[visual ratings](recorded/ratings.json) preserve the evidence for this configuration.

## Geometry and semantic quality

The recorded 20-description run returned 20 valid contours, 13 recognizable
subjects, and 7 complete attribute matches. Five successful matches came from
reviewed outlines; two came from generated images. Only 2 of 15 image-generated
descriptions showed all requested features. The 80% recognition and attribute
targets remain unmet. These were caption-visible assistant judgments; reviewed
poses were developed with knowledge of the prompts, and no independent panel or
cloud benchmark was performed.

The recorded CPU run had a 16.59-second median for 15 uncached image requests and
an 88.7-ms median for cached 16,384-point resampling. Its highest sampled serving
RSS sum was 2.872 GB at 0.2-second intervals. RSS sampling can miss shorter peaks
and count shared pages more than once. See [memory](recorded/memory.json),
[cache timings](recorded/generated-cache.json), and [offline evidence](recorded/offline.json).
These are historical measurements of the same model configuration, not a new
performance or memory benchmark of the cleanup.

## Cleanup verification

The migrated implementation passed 71 focused Python tests, including the 65-test
baseline, and all four browser regression groups. Browser checks cover projection,
placement geometry, rotation, provenance-preserving GPX/GeoJSON, and debounce/stale
response handling. [Browser results](verification/browser-checks.json) ·
[Browser screenshot](verification/browser-checks.jpg)

A fresh-cache replay through the real map matched all 20 recorded coordinate
arrays exactly, including 15 new image generations. Catalogue controls passed
at 3, 128, 256 and 16,384 points. Resampling a generated outline to 16,384 points
required zero new image attempts. [Replay summary](verification/replay/summary.json) ·
[Per-request results](verification/replay/records.json)

The default Compose configuration validates with Compose 2.36.2. No Docker daemon
is available on this host, so the Linux image and cgroup memory limit have not
been exercised. [Map routing evidence](../map/LIVE-REPORT.md) is retained separately;
the browser fixture uses synthetic paths and does not establish real street fidelity.

After removing the obsolete files, the complete launcher started the map and all
three internal service processes in 2.85 seconds. A fresh image request still
matched the recorded coordinates, and cached resampling made no image attempts.
All four owned children exited during shutdown; the installed `shaper` command
then restarted the application successfully. The extracted wheel also passed
catalogue generation and map/static-asset checks outside the checkout.
[Post-cleanup requests](verification/after-cleanup/summary.json) ·
[Shutdown](verification/shutdown-full.json) · [Packaging](verification/packaging.json)

The [explicit removal inventory](cleanup-inventory.json) records 15,308 removed
files totaling 31,744,219,773 logical bytes. This includes unused models,
preparation environments, training, backups, old UIs and backends, and evaluations.
The five serving model/tokenizer files, catalogue assets, working environment,
credentials file, and current route/generated-shape caches were preserved.

Reproduce with `python -m pytest -q` and, with the app running,
`python -m scripts.check_service --full --output .cache/new-service-check`.
