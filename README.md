# shaper-gps

**Local AI-powered GPS art generator and route planner.**

shaper-gps turns an object name or description into exactly **N `[x, y]` pairs**
for a closed 2D outline. Coordinates lie in **[-1, 1]**, with their bounding box
centered at **[0, 0]**. The map UI places that figure on a map and fits it to
walking or bicycle paths for GPS art.

The current map generator combines a local outline catalogue with three models
working in sequence: **Qwen3** interprets text, **DreamShaper** generates an image,
and **U²-Net small** extracts its foreground. Known names, countries, and reviewed
poses use sourced outlines directly; other descriptions use the image pipeline.

**Generation quality remains experimental.** The reviewed hybrid service returned
valid contours for 20/20 descriptions, recognizable subjects for 13/20, and all
requested attributes for 7/20. Valid geometry does not establish semantic accuracy.
See the [current comparison and limitations](evaluation/service/README.md).

## UI example

![shaper-gps map UI with figure generation, placement controls, and a sourced star outline over central London](evaluation/map/map-desktop.png)

Describe a figure or import its coordinates, choose a location, then drag, resize,
and rotate the outline. Select **Walking** or **Bicycle** to fit it to streets,
compare the intended figure with the route, and export **GPX** or **GeoJSON**.

The screenshot shows a sourced star placed in London. See a
[completed walking-route example in Barcelona](evaluation/map/live-walking.png)
and its [recorded route measurements](evaluation/map/LIVE-REPORT.md).

## Service architecture

```mermaid
flowchart TD
    Browser["Map UI"] --> Map["Map API: port 8002"]
    Map --> Selector["Hybrid selector: port 8000"]
    Selector -->|Known name, country, or reviewed pose| Catalogue["Local sourced outline"]
    Selector -->|Unmatched description| Qwen["Qwen3: spelling and caption"]
    Qwen -->|Corrected spelling to recheck| Selector
    Qwen -->|Caption without a catalogue match| Dream["DreamShaper: studio image"]
    Dream --> Mask["U²-Net small: foreground mask"]
    Mask --> Trace["Trace and validate outer contour"]
    Catalogue --> Sample["Normalize and sample N points"]
    Trace --> Sample
    Sample -->|Points and provenance| Map
    Map -->|Placed figure and route| Browser
    Map -->|Street routing and location search| ORS["openrouteservice"]
```

| Model | Responsibility | Runtime |
| --- | --- | --- |
| Qwen3-0.6B Q8_0 | Check plausible spelling corrections and write a caption preserving the requested subject and features | llama.cpp on CPU |
| DreamShaper-8-LCM | Render a 512 × 512 studio image from the checked caption in four diffusion steps | stable-diffusion.cpp on CPU |
| U²-Net small (`u2netp.onnx`) | Separate the foreground from that image using a 256 × 256 mask | OpenCV DNN on CPU |

Catalogue matching, contour tracing, validation, and coordinate sampling are
deterministic code. Qwen supplies text to the image model; the generated image
passes to the foreground model, then to geometry processing.

1. The selector first checks exact names, countries, and reviewed poses. A pose
   matches only when the reviewed outline supports all requested features.
2. If needed, Qwen checks a plausible typo and the selector tries the corrected
   description again. Tied spelling candidates return a clarification error.
3. If no complete catalogue match exists, Qwen writes an image caption. A content
   check rejects dropped or invented words and uses the original description with
   a composition cue when necessary.
4. DreamShaper renders the subject, U²-Net masks it, and the geometry code traces
   one outer boundary. Invalid extracted geometry permits one new image seed
   before an explicit failure. This retry checks geometry, not recognition.
5. The service samples the validated outline and returns `points` with `provenance`.
   Retrieved outlines carry source attribution; generated outlines carry model,
   seed, and cache metadata. Interpretations and full generated contours are
   cached separately, so changing N reuses the same shape without new inference.

The output supports **3–16,384 points**, with x east/right and y north/up. The last
point is distinct from the first; the consumer closes the outline. Only one
external silhouette is represented, without holes or interior detail. Sampling
retains important corners, so spacing is not strictly uniform. These are figure
coordinates; the map handles geographic projection, scale, rotation, and routing.

## Run the hybrid service

The [supervisor](shaper/service.py) starts and checks these local processes,
then shuts down its children when stopped:

| Process | Port | Purpose |
| --- | ---: | --- |
| Map API and UI (`route_planner.api`) | 8002 | Browser entry point; proxies figure generation and handles route fitting |
| Hybrid API (`shaper.hybrid_server`) | 8000 | Catalogue selection, Qwen interpretation, and image requests |
| Qwen interpreter (`llama-server`) | 18109 | Internal text inference |
| Image API (`shaper.image_server`) | 8009 | Rendering orchestration, foreground masking, and contour caching |
| Native image worker (`sd-server`) | 18089 | DreamShaper inference; released after rendering, before masking |

Use Python 3.12 or newer. From the `shaper-gps` project root:

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.lock
uv pip install --python .venv/bin/python -e '.[test]'
.venv/bin/python scripts/download_models.py --verify-only
.venv/bin/python scripts/install_runtime.py --verify-only
```

The prepared checkout already contains the five serving assets and CPU runtimes.
For a fresh setup, install `.[prepare]` and run the model downloader and runtime
installer without `--verify-only`. Preparation uses explicit downloads and may
build the pinned native image runtime; inference never downloads files.

Start the whole application:

```sh
.venv/bin/python -m shaper --cache-dir .cache
```

Open **http://127.0.0.1:8002**. If that map already runs and forwards to port 8000,
add `--existing-map`. The hybrid API's `/ready` checks both model services;
the map's `/health` checks map liveness. To request coordinates through the map:

```sh
curl --fail http://127.0.0.1:8002/generate -H 'Content-Type: application/json' \
  -d '{"text":"a dog sitting with its tail curled upward","points":256}'
```

The response contains `{"points": [[x, y], ...], "provenance": {...}}`.
`dog` selects a standing outline; the seated-dog description selects the reviewed
seated pose. A description without a complete catalogue match uses the models.
See [map configuration and exports](map_ui/README.md).

For Linux CPU packaging, use the default Compose configuration:

```sh
docker compose build
docker compose up -d --no-build
```

This runs the cooperating services in one container with four CPUs and a hard
**3,000,000,000-byte memory limit**, read-only model mounts, and persistent caches.
Only port 8002 is published, on loopback. The model and tokenizer files total
2,784,411,326 bytes; catalogue, runtimes, dependencies, and cache are additional.
The supervisor lets Qwen release idle model memory and releases the native image
worker before foreground inference to reduce memory overlap.

Figure generation runs locally without outbound network access. Browser basemap
tiles and openrouteservice routing/search require network access; street routing
and search also require `ORS_API_KEY`. The hybrid Compose network is internal,
so enabling those server-side features requires an outbound network configuration.
Compose configuration was validated; the Linux image and its memory limit have
not been exercised on this host. Local CPU measurements and quality limits are
in the [comparison](evaluation/service/README.md); model files,
checksums, and deployment requirements are in the
[CPU deployment guide](deploy/README.md).

## Configuration and maintenance

The repository and Python distribution are named `shaper-gps`. The `shaper`
command and Python package retain their existing names.

`shaper` is the installed equivalent of `python -m shaper`. Both launch only this
application. `--existing-map` leaves an independently running port 8002 map in
place; `--cache-dir` controls interpretation and image caches. `LLAMA_SERVER`
overrides automatic discovery of the pinned llama.cpp executable. For an installed
wheel, set `SHAPER_ROOT` to the directory containing `assets/`, `models/`, and
`.runtime/`; source checkouts discover their root automatically. Set `MAP_UI_DIR`
only when overriding the bundled map frontend.

Copy `.env.example` to `.env` if needed and set `ORS_API_KEY` for routing and
location search. Keep credentials server-side. Route-cache, tile-provider, and
routing-quota settings are documented in the [map guide](map_ui/README.md).

The five model/tokenizer checksums, revisions, and image profile are pinned in
[the service manifest](shaper/data/service.lock.json). Native image binary hashes
live in `.runtime/sd-runtime.lock.json`; the pinned Qwen runtime release is in
[runtime.lock.json](runtime.lock.json). Retain model cards and licences alongside
the weights. The catalogue remains an attributed source asset; keep
[its attribution](assets/ATTRIBUTION.md) with displayed or exported outlines.

Catalogue maintenance tools remain available:

```sh
uv pip install --python .venv/bin/python -e '.[catalog]'
.venv/bin/python scripts/download_catalog_sources.py --verify-only
.venv/bin/python scripts/build_outline_catalog.py
.venv/bin/python scripts/add_emoji_catalog.py
.venv/bin/python -m scripts.prepare_seated_dog
```

## Verification

```sh
.venv/bin/python -m pytest -q
# With the application running; use a fresh output directory:
.venv/bin/python -m scripts.check_service --full --output .cache/new-service-check
```

The service check compares all 20 recorded shapes, tests catalogue controls at
3, 128, 256, and 16,384 points, and checks cached resampling without image inference.
[Current-service evidence](evaluation/service/README.md) records the original
quality limits and the cleanup verification. Browser fixtures and real street
routing checks are described in the [map guide](map_ui/README.md).
