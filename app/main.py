"""FastAPI application entrypoint for CobraVoz."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, Settings, get_settings
from app.routes.citas import router as citas_router
from app.routes.cobros import router as cobros_router
from app.routes.webhooks import router as webhooks_router
from app.routes.ws import router as ws_router
from app.services.db import CobroRepository
from app.services.guardrails import RateLimiter
from app.services.pey import PeyClient
from app.services.realtime import RealtimeHub

STATIC_DIR: Path = BASE_DIR / "static"


def create_app(
    settings: Optional[Settings] = None,
    repo: Optional[CobroRepository] = None,
    pey_client: Optional[PeyClient] = None,
) -> FastAPI:
    """Build and wire the CobraVoz FastAPI application."""
    resolved_settings = settings or get_settings()
    app = FastAPI(
        title="CobraVoz",
        description="Harness de cobro presencial por voz con Gemini Live y CoDi vía Pey",
        version="0.2.0",
    )

    app.state.settings = resolved_settings
    app.state.repo = repo or CobroRepository(resolved_settings)
    app.state.pey_client = pey_client or PeyClient(resolved_settings)
    app.state.hub = RealtimeHub()
    app.state.rate_limiter = RateLimiter(max_requests=resolved_settings.rate_limit_per_minute)

    app.include_router(cobros_router)
    app.include_router(citas_router)
    app.include_router(webhooks_router)
    app.include_router(ws_router)

    @app.middleware("http")
    async def no_cache_static_html(request: Request, call_next):
        response = await call_next(request)
        if request.url.path in {"/", "/manifest.webmanifest", "/sw.js"} or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    async def manifest() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "manifest.webmanifest",
            media_type="application/manifest+json",
        )

    @app.get("/sw.js", include_in_schema=False)
    async def service_worker() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Service-Worker-Allowed": "/"},
        )

    return app


app = create_app()
