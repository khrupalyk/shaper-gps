"""Run with: uvicorn route_planner.api:app --port 8002 --workers 1."""
from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator

from .geometry import validate_points
from .provider import ORSProvider, RouteError
from .service import RouteCache, RouteService


class FigureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    points: list = Field(min_length=3, max_length=16384)
    provenance: Optional[dict] = None

    @field_validator("points")
    @classmethod
    def valid_points(cls, value):
        validate_points(value)
        return value


class FitRequest(FigureRequest):
    center: tuple[float, float]
    size_m: float = Field(default=2000, ge=100, le=20000)
    rotation_deg: float = Field(default=0, ge=-360, le=360)
    mode: Literal["walking", "bicycle"] = "walking"
    tolerance_m: float = Field(default=100, ge=25, le=250)
    @field_validator("center")
    @classmethod
    def valid_center(cls, value):
        if not -180 <= value[0] <= 180 or not -85 <= value[1] <= 85:
            raise ValueError("Center must be [longitude, latitude], latitude between -85 and 85.")
        return value


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: StrictStr = Field(min_length=1, max_length=500)
    points: StrictInt = Field(default=128, ge=3, le=16384)


def create_app(provider=None, cache_path=None, ui_dir=None, generator_client=None):
    @asynccontextmanager
    async def lifespan(app):
        load_dotenv(Path(os.getenv("SHAPER_ROOT", Path(__file__).resolve().parent.parent)) / ".env")
        app.state.provider = provider or ORSProvider(os.getenv("ORS_API_KEY", ""), per_minute=int(os.getenv("ORS_CALLS_PER_MINUTE", "20")))
        app.state.cache = RouteCache(cache_path or os.getenv("ROUTE_CACHE_PATH", ".cache/routes/routes.sqlite3"))
        app.state.service = RouteService(app.state.provider, app.state.cache)
        app.state.generator = generator_client or httpx.AsyncClient(timeout=120)
        yield
        tasks = list(app.state.service.inflight.values())
        for task in tasks:
            task.cancel()
        if tasks:
            import asyncio
            await asyncio.gather(*tasks, return_exceptions=True)
        app.state.cache.close()
        if provider is None:
            await app.state.provider.client.aclose()
        if generator_client is None:
            await app.state.generator.aclose()

    app = FastAPI(title="Shaper Routes", version="0.1.0", lifespan=lifespan)
    ui_path = Path(ui_dir or os.getenv("MAP_UI_DIR", Path(__file__).resolve().parent.parent / "map_ui")).resolve()
    app.mount("/static", StaticFiles(directory=ui_path), name="map-ui")

    @app.middleware("http")
    async def limits(request, call_next):
        if request.method == "POST":
            size = 0
            chunks = []
            async for chunk in request.stream():
                size += len(chunk)
                if size > 2_000_000:
                    return JSONResponse({"detail": "Request is too large."}, status_code=413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    @app.exception_handler(RouteError)
    async def route_error(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status,
            headers={"Retry-After": str(exc.retry_after)} if exc.retry_after else None)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse({"detail": "; ".join(e["msg"] for e in exc.errors())}, status_code=422)

    @app.exception_handler(OSError)
    async def storage_error(request, exc):
        return JSONResponse({"detail": "The route cache is unavailable."}, status_code=500)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(ui_path / "index.html")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/config")
    def config():
        return {"routing_ready": bool(app.state.provider.key), "provider": "openrouteservice",
                "tile_url": os.getenv("MAP_TILE_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png"),
                "tile_attribution": os.getenv("MAP_TILE_ATTRIBUTION", '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'),
                "default_center": [-0.1276, 51.5072], "default_size_m": 2000}

    @app.post("/fit-route")
    async def fit_route(request: FitRequest):
        return await app.state.service.fit(request)

    @app.post("/validate-figure")
    async def validate_figure(request: FigureRequest):
        return {"points": validate_points(request.points), "provenance": request.provenance}

    @app.get("/search")
    async def search(q: str = Query(min_length=2, max_length=200)):
        return {"results": await app.state.provider.search(q)}

    @app.post("/generate")
    async def generate(request: GenerateRequest):
        url = os.getenv("SHAPER_GENERATOR_URL", "http://127.0.0.1:8000").rstrip("/")+"/generate"
        try:
            response = await app.state.generator.post(url, json=request.model_dump())
            if response.status_code == 422:
                try:
                    detail = response.json().get("detail")
                except (ValueError, AttributeError):
                    detail = None
                if isinstance(detail, str) and detail.startswith(("Did you mean ", "Description exceeds ")):
                    raise HTTPException(422, detail[:320])
            if not response.is_success:
                raise HTTPException(response.status_code if response.status_code in (422, 429, 502, 503, 504) else 502,
                                    "The shape generator could not produce this figure. You can import coordinates instead.")
            data = response.json()
            validate_points(data["points"])
            return {"points": data["points"], "provenance": data.get("provenance")}
        except httpx.TimeoutException:
            raise HTTPException(504, "The shape generator timed out.") from None
        except httpx.HTTPError:
            raise HTTPException(503, "The shape generator is unavailable. Import coordinates or start it on port 8000.") from None
        except (ValueError, KeyError, TypeError):
            raise HTTPException(502, "The shape generator returned an invalid outline.") from None

    return app


app = create_app()
