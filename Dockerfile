FROM debian:trixie-slim AS native
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake git ca-certificates libssl-dev && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git init llama && git -C llama fetch --depth 1 https://github.com/ggml-org/llama.cpp.git 69ee2ecc0150ba7d1204a7f7393dfd651569db8c && git -C llama checkout --detach FETCH_HEAD
RUN cmake -S llama -B llama/build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_METAL=OFF -DGGML_CUDA=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=ON && cmake --build llama/build --target llama-server -j4
RUN git init sd && git -C sd fetch --depth 1 https://github.com/leejet/stable-diffusion.cpp.git f5df5f8b84f139f1e80496902da90798a0d92896 && git -C sd checkout --detach FETCH_HEAD && git -C sd submodule update --init --depth 1 ggml
RUN cmake -S sd -B sd/build -DCMAKE_BUILD_TYPE=Release -DSD_BUILD_EXAMPLES=ON -DSD_SERVER_BUILD_FRONTEND=OFF -DSD_WEBP=OFF -DSD_WEBM=OFF -DGGML_NATIVE=OFF -DGGML_BLAS=OFF -DGGML_METAL=OFF -DGGML_CUDA=OFF && cmake --build sd/build --target sd-server -j4

FROM python:3.12.14-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libssl3t64 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY --from=native /src/llama/build/bin/ /opt/llama/
COPY --from=native /src/sd/build/bin/sd-server .runtime/sd-build/bin/sd-server
COPY --from=native /src/sd/LICENSE /opt/licenses/stable-diffusion.cpp
COPY --from=native /src/llama/LICENSE /opt/licenses/llama.cpp
# The lock records this Linux build. The local Mac executable has its own checksum.
RUN python -c "import hashlib,json,pathlib; p=pathlib.Path('.runtime/sd-build/bin/sd-server'); d=pathlib.Path('.runtime'); d.mkdir(parents=True); (d/'sd-runtime.lock.json').write_text(json.dumps(dict(revision='f5df5f8b84f139f1e80496902da90798a0d92896',files=[dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())])))"
COPY shaper ./shaper
COPY route_planner ./route_planner
COPY map_ui ./map_ui
ENV LD_LIBRARY_PATH=/opt/llama LLAMA_SERVER=/opt/llama/llama-server SHAPER_ROOT=/app SHAPER_MAP_HOST=0.0.0.0 ROUTE_CACHE_PATH=/cache/routes.sqlite3 VECLIB_MAXIMUM_THREADS=4 OMP_NUM_THREADS=4
EXPOSE 8002
CMD ["python", "-m", "shaper", "--cache-dir", "/cache"]
