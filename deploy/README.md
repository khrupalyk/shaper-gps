# CPU map service deployment

The default `Dockerfile` and `compose.yaml` run the port 8002 map with its catalogue,
Qwen interpreter, DreamShaper studio renderer, and U²-Net foreground extractor.
One container has four CPUs, a 3,000,000,000-byte memory limit, and the same combined
memory/swap limit. Only port 8002 is published, on loopback.

```sh
docker compose build
docker compose up -d --no-build
curl --fail http://127.0.0.1:8002/health
curl --fail http://127.0.0.1:8002/generate -H 'Content-Type: application/json' \
  -d '{"text":"a dog sitting with its tail curled upward","points":256}'
```

Mount `assets/` and the five read-only model/tokenizer files listed in
[Compose](../compose.yaml). They total 2,784,411,326 bytes; revisions and SHA-256
checksums are pinned in [the service manifest](../shaper/data/service.lock.json).
Retain their model cards, licences, and the catalogue attribution when copying.
The image worker verifies its model files and native executable at startup.

The build downloads pinned llama.cpp and stable-diffusion.cpp source revisions
and Python dependencies. Runtime inference makes loopback calls only and does not
download models. The native image worker is released before foreground masking;
the text interpreter releases idle model memory. The `figure-cache` volume stores
interpretations, contours, and routes across restarts.

The default Compose network is internal. Offline figure generation works with
this configuration. Enable an outbound network and provide `ORS_API_KEY` through
your deployment environment to use server-side street routing and location search.
Browser basemap tiles have separate network requirements. Bind an ingress or
reverse proxy to the loopback endpoint when remote access is required.

The native macOS CPU service has been exercised separately. Compose configuration
validation does not establish Linux image execution, cgroup memory behavior, or
cloud performance; see the [verification record](../evaluation/service/README.md).
