"""Internal inference API; the map on port 8002 is the public interface."""
from contextlib import asynccontextmanager
import logging
import threading
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from .common import BackendTimeout, BackendUnavailable, GenerationError


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: StrictStr = Field(min_length=1, max_length=500)
    points: StrictInt = Field(default=128, ge=3, le=16384)


class GenerateResponse(BaseModel):
    points: list[list[float]]
    provenance: Optional[dict] = None


def create_app(model):
    @asynccontextmanager
    async def lifespan(app):
        app.state.model = model
        app.state.capacity = threading.BoundedSemaphore(1)
        yield

    app = FastAPI(title="Shaper", version="0.2.0", lifespan=lifespan)

    @app.get("/config")
    def config():
        return {"backend": app.state.model.backend,
                "model": app.state.model.model_key,
                "min_points": 3, "max_points": 16384}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        try:
            app.state.model.check_ready()
        except (GenerationError, KeyError, TypeError) as exc:
            raise HTTPException(503, "Local model is not ready.") from exc
        return {"status": "ready", "model": app.state.model.model_key}

    @app.post("/generate", response_model=GenerateResponse, response_model_exclude_none=True)
    def generate(request: GenerateRequest):
        if not app.state.capacity.acquire(blocking=False):
            raise HTTPException(429, "Generator is busy; retry shortly.", headers={"Retry-After": "1"})
        try:
            points = app.state.model.generate(request.text, request.points)
            provenance = getattr(app.state.model, "last_run", {}).get("provenance")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except BackendTimeout as exc:
            raise HTTPException(504, str(exc)) from exc
        except BackendUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except GenerationError as exc:
            raise HTTPException(502, str(exc)) from exc
        except OSError as exc:
            logging.exception("Local cache or filesystem failure")
            raise HTTPException(500, "Local cache is unavailable.") from exc
        finally:
            app.state.capacity.release()
        return {"points": points, "provenance": provenance}

    return app
def managed_app(model, shutdown):
    """Finish cleanup before uvicorn replays its terminating OS signal."""
    app = create_app(model)
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        try:
            async with original(app):
                yield
        finally:
            shutdown()

    app.router.lifespan_context = lifespan
    return app

