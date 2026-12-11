from __future__ import annotations

from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import DEFAULT_DB_PATH, FRONTEND_DIST_DIR
from backend.db import Database
from backend.services.discovery import DiscoveryService
from backend.services.enrichment import EnrichmentService
from backend.services.openalex import OpenAlexClient, OpenAlexRateLimitError

from backend.api.routes_discover import router as discover_router
from backend.api.routes_professors import router as professors_router
from backend.api.routes_outreach import router as outreach_router
from backend.api.routes_settings import router as settings_router


class AppServices:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db = Database(db_path or DEFAULT_DB_PATH)
        self.db.init_schema()
        self.openalex = OpenAlexClient(self.db)
        self.discovery = DiscoveryService(self.db, self.openalex)
        self.enrichment = EnrichmentService(self.db, self.discovery)


def create_app(
    db_path: Path | None = None,
    static_dir: Path | None = FRONTEND_DIST_DIR,
) -> FastAPI:
    app = FastAPI(
        title="US CS & Tech Scholarship Outreach Tool",
        version="1.0.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.services = AppServices(db_path=db_path)

    @app.exception_handler(OpenAlexRateLimitError)
    async def openalex_rate_limit_handler(
        request: Request, exc: OpenAlexRateLimitError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={
                "detail": exc.message,
                "remaining": exc.remaining,
                "reset": exc.reset,
            },
        )

    @app.get("/api/health")
    async def health() -> dict:
        roster = app.state.services.db.get_roster_stats()
        return {"status": "ok", **roster}

    app.include_router(discover_router)
    app.include_router(professors_router)
    app.include_router(outreach_router)
    app.include_router(settings_router)

    if static_dir is not None and Path(static_dir).exists():
        dist_path = Path(static_dir)
        assets_dir = dist_path / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        index_file = dist_path / "index.html"

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                return JSONResponse({"detail": "API route not found"}, status_code=404)
            dist_resolved = dist_path.resolve()
            if full_path:
                candidate = (dist_path / full_path).resolve()
                if candidate.is_relative_to(dist_resolved) and candidate.is_file():
                    return FileResponse(candidate)
            if index_file.is_file():
                return FileResponse(index_file)
            return JSONResponse({"detail": "Frontend build not found"}, status_code=404)

    return app
