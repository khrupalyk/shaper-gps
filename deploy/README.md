# CPU map service deployment

With Make and Docker Compose available and Docker running, launch from the
repository root:

```sh
make run
curl --fail http://127.0.0.1:8002/health
curl --fail http://127.0.0.1:8002/generate -H 'Content-Type: application/json' \
  -d '{"text":"a dog sitting with its tail curled upward","points":256}'
```

The first run downloads and prepares the five model and tokenizer files in
`models/`, totaling 2,784,411,326 bytes. Subsequent runs verify and reuse the
files. Revisions and SHA-256 checksums are pinned in the
[service manifest](../shaper/data/service.lock.json). Retain the model cards,
licences, and catalogue attribution when copying the files.

The build downloads pinned llama.cpp and stable-diffusion.cpp sources and Python
dependencies. The serving container runs the map, catalogue, Qwen, DreamShaper,
and U²-Net with four CPUs, a 3,000,000,000-byte memory limit, and the same combined
memory and swap limit. It mounts `models/` and `assets/` read-only. The native
image worker is released before foreground masking, and the text interpreter
releases idle model memory.

The map proxy publishes port 8002 on loopback. With an empty `ORS_API_KEY`, the
serving container runs on an internal network. Set the key in `.env` or the shell
before launching to enable outbound openrouteservice routing and location search.
The browser fetches basemap tiles separately.

Stop with `docker compose down`. The `figure-cache` volume keeps interpretations,
contours, and routes across restarts, and the models remain in `models/`.

See the [verification record](../evaluation/service/README.md) for the native
macOS CPU measurements and service quality results.
